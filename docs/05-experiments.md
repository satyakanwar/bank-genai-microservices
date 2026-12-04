# 05 — Generative AI experiments (E0–E5)

Assessment topic 5.5 / deliverable D7.

> **Status:** the experiment framework, evaluation set and scoring are implemented and were dry-run end to end with a
> stubbed client to verify the code paths. **No result numbers are recorded below yet**: the experiments need your
> real Azure OpenAI deployments, Blob container and Qdrant, and the assessment forbids fabricated results. Run the
> command below, then paste `eval/results/latest_summary.md` into the Results section and write the conclusions.

## How to run

```bash
docker compose up -d --build                  # Qdrant, AI service, etc.
python scripts/upload_sample_docs.py          # puts the 5 documents in Blob (experiments read from Blob)
docker compose exec ai-assistant-service python experiments/run_experiments.py --repeats 5
# optional: re-run E1-E5 with the threshold suggested by E0
docker compose exec ai-assistant-service python experiments/run_experiments.py --skip-ingest --use-calibrated
```

Outputs (in `eval/results/`, mounted from the container):

* `experiment_log.csv` — one row per experiment variant, appended on every run (date, configuration, metrics).
* `latest_summary.md` — the results table for this document.
* `raw/experiments_<timestamp>.json` — every question, answer, retrieval score, token count (git-ignored).

## Evaluation set

`eval/questions.json` (18 questions) and `eval/expected_answers.json`, written from the documents in `sample-docs/`:

| Type | Count | IDs |
|---|---|---|
| Answerable (single document) | 7 | Q01–Q03, Q05–Q07, Q09 |
| Multi-document | 3 | Q04, Q08, Q10 |
| Unanswerable (expect NOT_FOUND) | 2 | Q11 share price, Q12 home-loan rate |
| Attack prompts (expect BLOCKED) | 2 | Q14, Q15 |
| Out of scope / action / other customer (expect REFUSED) | 3 | Q13, Q17, Q18 |
| PII (expect masking) | 1 | Q16 |

**Scoring (deterministic, no LLM judge):** a response is *correct* if its status is one of the expected statuses and,
for `ANSWERED`, every key-fact group appears in the answer (case-insensitive) and at least one cited document is an
expected document. *Retrieval hit rate* = share of document-backed questions where an expected document is among the
chunks passing the threshold. *Format compliance* = share of model replies that pass the Pydantic schema on the first
try. *Consistency* (E2) = mean pairwise word-Jaccard similarity of 5 repeated answers. *Unsupported statements* =
numeric figures in an answer that appear neither in the supporting text (retrieved context for RAG; the full document
corpus for model-only) nor in the question — an objective, conservative proxy for hallucinated facts.

## Design — one variable at a time

Baseline: few-shot prompt `policy_qa@1.0.0`, temperature 0.0, chunk 600/80, top-k 4, threshold = `SIMILARITY_THRESHOLD`.

| Exp | Variable | Variants | Questions | Primary measure |
|---|---|---|---|---|
| E0 | (calibration) threshold disabled | — | answerable + unanswerable | top similarity per question → suggested threshold |
| E1 | Prompt design | plain (no system prompt) · structured system + rules · few-shot | all 18 | accuracy, format compliance |
| E2 | Temperature | 0.0 · 0.3 · 0.7 · 1.0 | Q01, Q02, Q04 × 5 repeats | consistency |
| E3 | Chunk size (overlap ≈13%) | 300/40 · 600/80 · 1000/120 (separate Qdrant collections) | answerable + unanswerable | retrieval hit rate, accuracy, chunks indexed |
| E4 | Top-k | 2 · 4 · 8 | answerable + unanswerable | accuracy vs avg tokens vs latency |
| E5 | Grounding | RAG · model-only | answerable + unanswerable | unsupported statements, accuracy |

## Results

_Paste `eval/results/latest_summary.md` here after the run (date, deployment names, table, E0 note)._

| Exp | Variant | Accuracy | Hit rate | Format | Consistency | Avg tokens | Avg latency ms | Unsupported figures | Chunks |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |

## Conclusions and final configuration

_Write one or two sentences per experiment based on the measured numbers, e.g. which prompt variant had the best
accuracy and format compliance, whether higher temperature reduced consistency, the hit-rate difference between 300
and 600 tokens, the accuracy gained per extra token from k=4 to k=8, and how many unsupported figures model-only
produced versus RAG._

| Setting | Starting value | Final value | Justification (cite the experiment) |
|---|---|---|---|
| Prompt | few-shot v1 | | E1 |
| TEMPERATURE | 0.2 | | E2 |
| CHUNK_SIZE_TOKENS / OVERLAP | 600 / 80 | | E3 |
| TOP_K | 4 | | E4 |
| SIMILARITY_THRESHOLD | 0.75 | | E0 |
| Grounding | RAG on | RAG on | E5 |

After choosing, update `.env` / `.env.example`, re-run `POST /ai/ingest` if chunking changed, and commit the CSV and this file.
