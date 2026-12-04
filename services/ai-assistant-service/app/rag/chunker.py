"""Token-based chunking with overlap. Chunks never cross a page boundary, so every
chunk has exactly one page number for citations."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from app.llm.tokens import decode, encode

NAMESPACE = uuid.UUID("6f1c2b8e-1d2a-4c3b-9a7e-5b0c1d2e3f40")


@dataclass
class Chunk:
    chunk_id: str        # human-readable stable id: <document>#p<page>#c<index>
    point_id: str        # deterministic UUID used as the Qdrant point id
    document_name: str
    page_number: int
    chunk_index: int
    text: str
    token_count: int
    text_hash: str


def chunk_pages(document_name: str, pages: list[tuple[int, str]], chunk_size: int, overlap: int) -> list[Chunk]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Require chunk_size > 0 and 0 <= overlap < chunk_size")
    chunks: list[Chunk] = []
    step = chunk_size - overlap
    for page_no, text in pages:
        tokens = encode(text)
        start = 0
        while start < len(tokens):
            window = tokens[start:start + chunk_size]
            piece = decode(window).strip()
            if piece:
                idx = len(chunks)
                text_hash = hashlib.sha256(piece.encode()).hexdigest()
                # Stable identity: same document + same chunking + same text => same point id.
                point_id = str(uuid.uuid5(NAMESPACE, f"{document_name}|{chunk_size}|{overlap}|{page_no}|{idx}|{text_hash}"))
                chunks.append(Chunk(chunk_id=f"{document_name}#p{page_no}#c{idx}", point_id=point_id,
                                    document_name=document_name, page_number=page_no, chunk_index=idx,
                                    text=piece, token_count=len(window), text_hash=text_hash))
            if start + chunk_size >= len(tokens):
                break
            start += step
    return chunks
