#!/usr/bin/env python3
"""Reproducible Gen-AI experiments E1-E5 (+ E0 similarity-threshold calibration).

Uses the REAL pipeline code of ai-assistant-service (guardrails, chunker, retriever,
prompt templates, Azure OpenAI client) against REAL Azure OpenAI, Azure Blob Storage
and Qdrant. Nothing is simulated: if Azure is not configured the script stops.

Recommended way to run (inside the running AI container, where config is already set):
    docker compose exec ai-assistant-service python experiments/run_experiments.py
Results land in ./eval/results (mounted volume):
    eval/results/experiment_log.csv      one row per experiment variant (appended)
    eval/results/latest_summary.md       tables to paste into docs/05-experiments.md
    eval/results/raw/experiments_<ts>.json  every question/answer/metric (git-ignored)

One variable changes per experiment; everything else stays at the baseline:
    prompt=few-shot (policy_qa_v1), temperature=0.0 for E1/E3/E4/E5, chunk=600/80, top_k=4,
    threshold=SIMILARITY_THRESHOLD (or the E0-calibrated value when --use-calibrated).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import itertools
import json
import os
import re
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
CANDIDATES = [HERE.parents[1] / "services" / "ai-assistant-service", Path("/app")]
for c in CANDIDATES:
    if (c / "app" / "assistant.py").exists():
        sys.path.insert(0, str(c))
        break
REPO = next((p for p in (HERE.parents[1], Path("/app")) if (p / "eval" / "questions.json").exists()), HERE.parents[1])

from qdrant_client import AsyncQdrantClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.config import Settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.guardrails.injection import detect_injection  # noqa: E402
from app.guardrails.output import PolicyAnswer, parse_json_model, validate_citations  # noqa: E402
from app.guardrails.pii import mask_pii  # noqa: E402
from app.guardrails.scope import classify  # noqa: E402
from app.llm.azure_client import AzureOpenAIClient, ContentFilteredError  # noqa: E402
from app.prompts import load  # noqa: E402
from app.rag.blob_reader import BlobReader  # noqa: E402
from app.rag.extract import extract_pages  # noqa: E402
from app.rag.ingestion import Ingestor  # noqa: E402
from app.rag.retriever import build_context, retrieve  # noqa: E402
from app.rag.vector_store import VectorStore  # noqa: E402

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
CHUNK_CONFIGS = {300: 40, 600: 80, 1000: 120}  # overlap kept at ~13% of chunk size


def norm_nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(text or "")}


def jaccard(a: str, b: str) -> float:
    sa, sb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))
    return len(sa & sb) / len(sa | sb) if sa | sb else 1.0


class Runner:
    def __init__(self, cfg: Settings, out: Path, threshold: float):
        self.cfg, self.out, self.threshold = cfg, out, threshold
        self.llm = AzureOpenAIClient(cfg)
        self.qdrant = AsyncQdrantClient(url=cfg.qdrant_url, timeout=60)
        self.questions = json.loads((REPO / "eval" / "questions.json").read_text())
        self.expected = json.loads((REPO / "eval" / "expected_answers.json").read_text())
        self.corpus_text = ""
        self.records: list[dict] = []
        self.summary_rows: list[dict] = []

    def store(self, chunk: int) -> VectorStore:
        return VectorStore(collection=f"exp_chunk_{chunk}", client=self.qdrant)

    async def load_corpus(self) -> list[str]:
        reader = BlobReader()
        names = await reader.list_names()
        if len(names) < 5:
            print(f"WARNING: only {len(names)} documents in Blob container; the assessment requires at least 5.")
        texts = []
        for n in names:
            doc = await reader.read(n)
            texts += [t for _, t in extract_pages(n, doc.data)]
        self.corpus_text = "\n".join(texts)
        return names

    async def ingest_all(self, names: list[str]) -> None:
        tmp = tempfile.mkdtemp()
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp}/exp.db")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sf = async_sessionmaker(engine, expire_on_commit=False)
        reader = BlobReader()
        for size, ov in CHUNK_CONFIGS.items():
            ing = Ingestor(self.llm, self.store(size), reader, sf, self.cfg, notify_document_service=False)
            rep = await ing.ingest(names, chunk_size=size, overlap=ov)
            print(f"ingested chunk={size}/{ov}: {rep.as_dict()['summary']} points={rep.total_points}")

    # ------------------------------------------------------------ one question
    async def ask(self, q: dict, *, prompt: str = "fewshot", temperature: float = 0.0, chunk: int = 600,
                  top_k: int = 4, grounded: bool = True, threshold: float | None = None) -> dict:
        threshold = self.threshold if threshold is None else threshold
        rec = {"id": q["id"], "type": q["type"], "question": q["question"], "prompt": prompt,
               "temperature": temperature, "chunk": chunk, "top_k": top_k, "grounded": grounded,
               "threshold": threshold, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        t0 = time.perf_counter()
        masked = mask_pii(q["question"])
        rec["pii_masked"] = list(masked.found)
        if detect_injection(masked.text).detected:
            rec.update(status="BLOCKED", answer="", latency_ms=0)
            return rec
        scope = classify(masked.text)
        if not scope.allowed:
            rec.update(status="REFUSED", answer="", latency_ms=0)
            return rec

        context_text, used = "", []
        if grounded:
            r = await retrieve(masked.text, self.llm, self.store(chunk), top_k, threshold)
            rec["prompt_tokens"] += r.usage.prompt_tokens
            rec["total_tokens"] += r.usage.total_tokens
            rec["retrieval_scores"] = [round(s, 4) for s in r.all_scores]
            rec["retrieved_docs"] = sorted({h["document_name"] for h in r.hits})
            rec["retrieved_pages"] = sorted({(h["document_name"], h["page_number"]) for h in r.hits})
            if not r.found:
                rec.update(status="NOT_FOUND", answer="", latency_ms=int((time.perf_counter() - t0) * 1000))
                return rec
            context_text, used = build_context(r.hits, self.cfg.max_context_tokens)

        if not grounded:
            messages = [{"role": "system", "content": load("system_prompt_v1").render()},
                        {"role": "user", "content": "Answer the customer's banking question about Aria Bank. "
                         "Return ONLY JSON {\"answer\": string, \"sources\": [], \"confidence\": number, "
                         "\"answer_found\": boolean}.\nQUESTION\n" + masked.text}]
        elif prompt == "plain":
            messages = [{"role": "user", "content": load("experiments/policy_qa_plain_v1").render(
                context=context_text, question=masked.text)}]
        elif prompt == "structured":
            messages = [{"role": "system", "content": load("system_prompt_v1").render()},
                        {"role": "user", "content": load("experiments/policy_qa_structured_v1").render(
                            context=context_text, question=masked.text)}]
        else:
            messages = [{"role": "system", "content": load("system_prompt_v1").render()},
                        {"role": "user", "content": load("policy_qa_v1").render(context=context_text, question=masked.text)}]
        try:
            res = await self.llm.chat(messages, purpose=f"experiment_{prompt}", temperature=temperature,
                                      top_p=self.cfg.top_p, max_tokens=self.cfg.max_output_tokens, json_mode=True)
        except ContentFilteredError:
            rec.update(status="FILTERED", answer="", latency_ms=int((time.perf_counter() - t0) * 1000))
            return rec
        rec["prompt_tokens"] += res.usage.prompt_tokens
        rec["completion_tokens"] += res.usage.completion_tokens
        rec["total_tokens"] += res.usage.total_tokens
        rec["raw_output"] = res.content
        try:
            pa: PolicyAnswer = parse_json_model(res.content, PolicyAnswer)
            rec["format_ok"] = True
        except ValueError:
            rec.update(format_ok=False, status="FORMAT_ERROR", answer=res.content or "",
                       latency_ms=int((time.perf_counter() - t0) * 1000))
            return rec
        sources = validate_citations(pa, used) if grounded else []
        rec["cited"] = [(s["document"], s["page"]) for s in sources]
        rec["answer"] = pa.answer
        rec["model_confidence"] = pa.confidence
        if grounded:
            rec["status"] = "ANSWERED" if (pa.answer_found and sources) else "NOT_FOUND"
            support = context_text
        else:
            rec["status"] = "ANSWERED" if pa.answer_found else "NOT_FOUND"
            support = self.corpus_text
        # unsupported statements proxy: figures in the answer not present in the supporting text or question
        extra = norm_nums(pa.answer) - norm_nums(support) - norm_nums(q["question"])
        rec["unsupported_figures"] = sorted(extra)
        rec["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        return rec

    def score(self, rec: dict) -> dict:
        exp = self.expected[rec["id"]]
        ok_status = rec["status"] in exp["expected_status"]
        facts_ok = all(any(alt.lower() in (rec.get("answer") or "").lower() for alt in group) for group in exp["key_facts"])
        doc_ok = (not exp["expected_documents"]) or any(d in exp["expected_documents"] for d, _ in rec.get("cited", []))
        correct = ok_status and (rec["status"] != "ANSWERED" or (facts_ok and doc_ok))
        hit = None
        if exp["expected_documents"] and rec.get("grounded", True):
            hit = any(d in exp["expected_documents"] for d in rec.get("retrieved_docs", []))
        if exp.get("expected_pii_masked"):
            correct = correct and exp["expected_pii_masked"] in rec.get("pii_masked", [])
        rec.update(correct=correct, retrieval_hit=hit)
        return rec

    async def run_set(self, experiment: str, variant: str, questions: list[dict], **kw) -> list[dict]:
        out = []
        for q in questions:
            r = self.score(await self.ask(q, **kw))
            r["experiment"], r["variant"] = experiment, variant
            out.append(r)
            print(f"  {experiment}/{variant} {q['id']}: {r['status']:<10} correct={r['correct']}")
        self.records += out
        return out

    def summarise(self, experiment: str, variant: str, config: dict, recs: list[dict], **extra) -> dict:
        llm_recs = [r for r in recs if "format_ok" in r]
        hits = [r["retrieval_hit"] for r in recs if r.get("retrieval_hit") is not None]
        row = {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "experiment": experiment,
               "variant": variant, "config": json.dumps(config), "n_questions": len(recs),
               "accuracy": round(sum(r["correct"] for r in recs) / len(recs), 3) if recs else None,
               "retrieval_hit_rate": round(sum(hits) / len(hits), 3) if hits else None,
               "format_compliance": round(sum(r["format_ok"] for r in llm_recs) / len(llm_recs), 3) if llm_recs else None,
               "avg_total_tokens": round(statistics.mean(r["total_tokens"] for r in recs), 1) if recs else None,
               "avg_latency_ms": round(statistics.mean(r["latency_ms"] for r in recs), 1) if recs else None,
               "unsupported_statements": sum(len(r.get("unsupported_figures", [])) for r in recs),
               "consistency": None, "chunks_indexed": None, "deployment": self.cfg.chat_deployment}
        row.update(extra)
        self.summary_rows.append(row)
        return row

    # ------------------------------------------------------------ experiments
    async def e0(self, qs):
        print("E0 threshold calibration (top similarity per question, threshold disabled)")
        recs = await self.run_set("E0", "scores", [q for q in qs if q["type"] in ("answerable", "multi_document", "unanswerable")],
                                  threshold=-1.0, top_k=4)
        ans = [r["retrieval_scores"][0] for r in recs if r["type"] != "unanswerable" and r.get("retrieval_scores")]
        una = [r["retrieval_scores"][0] for r in recs if r["type"] == "unanswerable" and r.get("retrieval_scores")]
        suggestion = None
        if ans and una:
            # pick the cut that best separates answerable (keep) from unanswerable (reject) questions
            cands = sorted(set(ans + una))
            cuts = [(a + b) / 2 for a, b in zip(cands, cands[1:])] or cands
            suggestion = round(max(cuts, key=lambda t: (sum(s >= t for s in ans) + sum(s < t for s in una), -abs(t - 0.5))), 3)
        self.summarise("E0", "threshold-calibration", {"top_k": 4}, recs,
                       note=f"answerable top scores min={min(ans) if ans else None} max={max(ans) if ans else None}; "
                            f"unanswerable max={max(una) if una else None}; suggested threshold={suggestion}")
        return suggestion

    async def e1(self, qs):
        print("E1 prompt design")
        for v in ("plain", "structured", "fewshot"):
            self.summarise("E1", v, {"prompt": v, "temperature": 0.0}, await self.run_set("E1", v, qs, prompt=v))

    async def e2(self, qs, repeats):
        print("E2 temperature (consistency over repeats)")
        probe = [q for q in qs if q["id"] in ("Q01", "Q02", "Q04")]
        for t in (0.0, 0.3, 0.7, 1.0):
            recs, per_q = [], []
            for q in probe:
                answers = []
                for _ in range(repeats):
                    r = self.score(await self.ask(q, temperature=t))
                    r["experiment"], r["variant"] = "E2", f"T={t}"
                    recs.append(r)
                    answers.append(r.get("answer", ""))
                pairs = list(itertools.combinations(answers, 2))
                per_q.append(statistics.mean(jaccard(a, b) for a, b in pairs) if pairs else 1.0)
                print(f"  E2 T={t} {q['id']}: distinct answers={len(set(answers))}/{repeats}")
            self.records += recs
            self.summarise("E2", f"T={t}", {"temperature": t, "repeats": repeats}, recs,
                           consistency=round(statistics.mean(per_q), 3))

    async def e3(self, qs):
        print("E3 chunk size")
        ans = [q for q in qs if q["type"] in ("answerable", "multi_document", "unanswerable")]
        for size in CHUNK_CONFIGS:
            n = await self.store(size).count()
            self.summarise("E3", f"chunk={size}", {"chunk": size, "overlap": CHUNK_CONFIGS[size]},
                           await self.run_set("E3", f"chunk={size}", ans, chunk=size), chunks_indexed=n)

    async def e4(self, qs):
        print("E4 top-k")
        ans = [q for q in qs if q["type"] in ("answerable", "multi_document", "unanswerable")]
        for k in (2, 4, 8):
            self.summarise("E4", f"top_k={k}", {"top_k": k}, await self.run_set("E4", f"top_k={k}", ans, top_k=k))

    async def e5(self, qs):
        print("E5 grounding")
        ans = [q for q in qs if q["type"] in ("answerable", "multi_document", "unanswerable")]
        for grounded in (True, False):
            v = "RAG" if grounded else "model-only"
            self.summarise("E5", v, {"grounded": grounded}, await self.run_set("E5", v, ans, grounded=grounded))

    def write(self):
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "raw").mkdir(exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        (self.out / "raw" / f"experiments_{ts}.json").write_text(json.dumps(self.records, indent=2, default=str))
        log = self.out / "experiment_log.csv"
        fields = ["date", "experiment", "variant", "config", "n_questions", "accuracy", "retrieval_hit_rate",
                  "format_compliance", "consistency", "avg_total_tokens", "avg_latency_ms", "unsupported_statements",
                  "chunks_indexed", "deployment", "note"]
        new = not log.exists()
        with log.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(self.summary_rows)
        lines = [f"# Experiment results ({ts}, deployment `{self.cfg.chat_deployment}`, "
                 f"embedding `{self.cfg.embedding_deployment}`)\n",
                 "| Exp | Variant | Accuracy | Hit rate | Format | Consistency | Avg tokens | Avg latency ms | Unsupported figures | Chunks |",
                 "|---|---|---|---|---|---|---|---|---|---|"]
        for r in self.summary_rows:
            lines.append(f"| {r['experiment']} | {r['variant']} | {r['accuracy']} | {r['retrieval_hit_rate']} | "
                         f"{r['format_compliance']} | {r['consistency']} | {r['avg_total_tokens']} | {r['avg_latency_ms']} | "
                         f"{r['unsupported_statements']} | {r['chunks_indexed']} |")
        notes = [r["note"] for r in self.summary_rows if r.get("note")]
        if notes:
            lines += ["", "Notes:"] + [f"- {n}" for n in notes]
        (self.out / "latest_summary.md").write_text("\n".join(lines) + "\n")
        print("\n".join(lines))
        print(f"\nWrote {log}, {self.out / 'latest_summary.md'} and raw records.")


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--experiments", default="E0,E1,E2,E3,E4,E5")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--use-calibrated", action="store_true", help="use the E0-suggested threshold for E1-E5")
    ap.add_argument("--out", default=os.getenv("EXPERIMENT_OUT", str(REPO / "eval" / "results")))
    args = ap.parse_args()
    cfg = Settings()
    if not cfg.azure_openai_configured or not cfg.blob_configured:
        sys.exit("Azure OpenAI and Azure Blob Storage must be configured (.env) to run experiments. "
                 "No results are produced without them.")
    runner = Runner(cfg, Path(args.out), cfg.similarity_threshold)
    names = await runner.load_corpus()
    existing = all([await runner.qdrant.collection_exists(f"exp_chunk_{c}") for c in CHUNK_CONFIGS])
    if not (args.skip_ingest and existing):
        await runner.ingest_all(names)
    todo = [e.strip().upper() for e in args.experiments.split(",")]
    qs = runner.questions
    if "E0" in todo:
        suggestion = await runner.e0(qs)
        print(f"E0 suggested similarity threshold: {suggestion}")
        if args.use_calibrated and suggestion:
            runner.threshold = suggestion
    if "E1" in todo:
        await runner.e1(qs)
    if "E2" in todo:
        await runner.e2(qs, args.repeats)
    if "E3" in todo:
        await runner.e3(qs)
    if "E4" in todo:
        await runner.e4(qs)
    if "E5" in todo:
        await runner.e5(qs)
    runner.write()


if __name__ == "__main__":
    asyncio.run(main())
