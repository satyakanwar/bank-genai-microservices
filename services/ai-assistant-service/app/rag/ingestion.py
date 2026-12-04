"""Ingestion pipeline: Azure Blob -> extract -> chunk -> Azure OpenAI embeddings -> Qdrant.

Duplicate prevention / re-ingestion:
* content_hash (SHA-256 of the blob bytes) identifies a document version.
* Unchanged document (same hash + same chunking config + vectors present) -> SKIPPED.
* Point ids are deterministic (uuid5 of document|chunking|page|chunk text hash), so a
  re-run upserts the same ids instead of adding duplicates.
* After upserting a new version, vectors whose content_hash differs are deleted.
"""
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from qdrant_client.http import models as qm
from sqlalchemy import select

from app.config import Settings, settings
from app.core.http_client import call_service
from app.llm.azure_client import AzureOpenAIClient
from app.models import IngestedDocument
from app.rag.blob_reader import BlobReader
from app.rag.chunker import chunk_pages
from app.rag.extract import extract_pages
from app.rag.vector_store import VectorStore

logger = logging.getLogger("ingestion")


@dataclass
class DocResult:
    document_name: str
    status: str  # INGESTED / SKIPPED / FAILED / REMOVED
    chunks: int = 0
    pages: int = 0
    version: int = 0
    content_hash: str = ""
    embedding_tokens: int = 0
    message: str = ""


@dataclass
class IngestReport:
    started_at: str
    duration_ms: int = 0
    documents: list[DocResult] = field(default_factory=list)
    total_points: int = 0

    def as_dict(self) -> dict:
        d = asdict(self)
        d["summary"] = {s: sum(1 for x in self.documents if x.status == s)
                        for s in ("INGESTED", "SKIPPED", "FAILED", "REMOVED")}
        return d


class Ingestor:
    def __init__(self, llm: AzureOpenAIClient, store: VectorStore, reader: BlobReader, session_factory,
                 cfg: Settings | None = None, notify_document_service: bool = True):
        self.llm, self.store, self.reader, self.sf = llm, store, reader, session_factory
        self.cfg = cfg or settings
        self.notify = notify_document_service

    async def _notify(self, name: str, status: str, chunks: int | None = None, message: str | None = None) -> None:
        if not self.notify:
            return
        try:
            await call_service("PATCH", f"{self.cfg.document_service_url}/internal/documents/{name}/ingestion",
                               json={"ingestion_status": status, "chunk_count": chunks, "message": message},
                               service="document-service")
        except Exception:
            logger.warning("could not update document-service status", extra={"extra_fields": {"document": name}})

    async def ingest(self, names: list[str] | None = None, force: bool = False,
                     chunk_size: int | None = None, overlap: int | None = None) -> IngestReport:
        started = time.perf_counter()
        report = IngestReport(started_at=datetime.now(timezone.utc).isoformat())
        targets = names or await self.reader.list_names()
        for name in targets:
            res = await self.ingest_one(name, force=force, chunk_size=chunk_size, overlap=overlap)
            report.documents.append(res)
        report.total_points = await self.store.count()
        report.duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info("ingestion run complete", extra={"extra_fields": report.as_dict()["summary"] |
                                                     {"total_points": report.total_points}})
        return report

    async def ingest_one(self, name: str, force: bool = False, chunk_size: int | None = None,
                         overlap: int | None = None) -> DocResult:
        size = chunk_size or self.cfg.chunk_size_tokens
        ov = self.cfg.chunk_overlap_tokens if overlap is None else overlap
        await self._notify(name, "INGESTING")
        try:
            blob = await self.reader.read(name)
            if blob is None:
                await self.remove(name)
                return DocResult(name, "REMOVED", message="Blob no longer exists; vectors removed")
            content_hash = hashlib.sha256(blob.data).hexdigest()
            async with self.sf() as session:
                reg = (await session.execute(select(IngestedDocument).where(
                    IngestedDocument.document_name == name))).scalar_one_or_none()
            existing = await self.store.count(name)
            if (not force and reg and reg.content_hash == content_hash and reg.chunk_size_tokens == size
                    and reg.chunk_overlap_tokens == ov and existing == reg.chunk_count and existing > 0):
                logger.info("document unchanged, skipped", extra={"extra_fields": {"document": name, "chunks": existing}})
                await self._notify(name, "INGESTED", existing, "Unchanged since last ingestion")
                return DocResult(name, "SKIPPED", chunks=existing, pages=reg.page_count, version=reg.version,
                                 content_hash=content_hash, message="Unchanged (same content hash)")

            pages = extract_pages(name, blob.data)
            if not pages:
                raise ValueError("No extractable text (is it a scanned/image-only PDF?)")
            chunks = chunk_pages(name, pages, size, ov)
            version = (reg.version + (0 if reg.content_hash == content_hash else 1)) if reg else 1
            document_id = hashlib.sha1(name.encode()).hexdigest()[:16]
            ingested_at = datetime.now(timezone.utc).isoformat()
            emb_tokens = 0
            if existing and (reg is None or reg.chunk_size_tokens != size or reg.chunk_overlap_tokens != ov):
                await self.store.delete_document(name)  # chunking changed: old chunk ids are not comparable
            for i in range(0, len(chunks), self.cfg.embedding_batch_size):
                batch = chunks[i:i + self.cfg.embedding_batch_size]
                emb = await self.llm.embed([c.text for c in batch], purpose="ingestion")
                emb_tokens += emb.usage.total_tokens
                await self.store.ensure_collection(len(emb.vectors[0]))
                await self.store.upsert([qm.PointStruct(id=c.point_id, vector=v, payload={
                    "document_id": document_id, "document_name": name, "blob_path": f"{self.reader.container}/{name}",
                    "page_number": c.page_number, "chunk_id": c.chunk_id, "chunk_index": c.chunk_index,
                    "chunk_text": c.text, "token_count": c.token_count, "upload_date": blob.last_modified,
                    "content_hash": content_hash, "version": version, "ingested_at": ingested_at,
                    "chunk_size_tokens": size, "chunk_overlap_tokens": ov}) for c, v in zip(batch, emb.vectors)])
            # remove vectors from older versions or other chunking configs of this document
            await self.store.delete_document(name, keep_hash=content_hash)

            async with self.sf() as session:
                reg = (await session.execute(select(IngestedDocument).where(
                    IngestedDocument.document_name == name))).scalar_one_or_none()
                if reg is None:
                    reg = IngestedDocument(document_name=name)
                    session.add(reg)
                reg.blob_path, reg.content_hash, reg.version = f"{self.reader.container}/{name}", content_hash, version
                reg.chunk_count, reg.page_count, reg.embedding_tokens = len(chunks), len(pages), emb_tokens
                reg.chunk_size_tokens, reg.chunk_overlap_tokens = size, ov
                reg.status, reg.message, reg.ingested_at = "INGESTED", None, datetime.now(timezone.utc)
                await session.commit()
            logger.info("document ingested", extra={"extra_fields": {
                "document": name, "pages": len(pages), "chunks": len(chunks), "version": version,
                "embedding_tokens": emb_tokens, "content_hash": content_hash[:12]}})
            await self._notify(name, "INGESTED", len(chunks))
            return DocResult(name, "INGESTED", chunks=len(chunks), pages=len(pages), version=version,
                             content_hash=content_hash, embedding_tokens=emb_tokens)
        except Exception as exc:
            logger.error("ingestion failed", extra={"extra_fields": {"document": name, "error": str(exc)[:300]}})
            await self._notify(name, "FAILED", message=str(exc)[:300])
            return DocResult(name, "FAILED", message=str(exc)[:300])

    async def remove(self, name: str) -> None:
        await self.store.delete_document(name)
        async with self.sf() as session:
            reg = (await session.execute(select(IngestedDocument).where(
                IngestedDocument.document_name == name))).scalar_one_or_none()
            if reg:
                reg.status, reg.chunk_count, reg.message = "REMOVED", 0, "Document deleted"
                await session.commit()
        logger.info("document vectors removed", extra={"extra_fields": {"document": name}})
