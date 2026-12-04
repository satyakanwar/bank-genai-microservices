"""Query side of RAG: embed question -> top-k search -> similarity threshold -> context."""
from __future__ import annotations

from dataclasses import dataclass

from app.llm.azure_client import AzureOpenAIClient, Usage
from app.llm.tokens import count_tokens
from app.rag.vector_store import VectorStore


@dataclass
class Retrieval:
    hits: list[dict]            # chunks that passed the threshold, best first
    all_scores: list[float]     # top-k scores before thresholding (for transparency/experiments)
    usage: Usage
    top_k: int
    threshold: float

    @property
    def found(self) -> bool:
        return bool(self.hits)

    @property
    def top_score(self) -> float:
        return self.hits[0]["score"] if self.hits else (self.all_scores[0] if self.all_scores else 0.0)


async def retrieve(question: str, llm: AzureOpenAIClient, store: VectorStore, top_k: int, threshold: float) -> Retrieval:
    emb = await llm.embed([question], purpose="query")
    results = await store.search(emb.vectors[0], top_k=top_k, threshold=None)
    scores = [r["score"] for r in results]
    hits = [r for r in results if r["score"] >= threshold]
    return Retrieval(hits=hits, all_scores=scores, usage=emb.usage, top_k=top_k, threshold=threshold)


def build_context(hits: list[dict], max_tokens: int) -> tuple[str, list[dict]]:
    """Numbered context blocks, trimmed to the token budget (keeps the best chunks)."""
    blocks, used, budget = [], [], max_tokens
    for i, h in enumerate(hits, start=1):
        block = f"[S{i}] document: {h['document_name']} | page: {h['page_number']}\n{h['chunk_text']}"
        t = count_tokens(block)
        if t > budget and blocks:
            break
        blocks.append(block)
        used.append(h)
        budget -= t
    return "\n\n".join(blocks), used
