from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.blob_store import blob_store
from app.core.database import get_session
from app.core.http_client import call_service
from app.core.security import CurrentUser, require_admin, require_internal
from app.models import Document
from app.validation import safe_name, validate

logger = logging.getLogger("documents")
router = APIRouter(prefix="/documents", tags=["documents"])
internal = APIRouter(prefix="/internal/documents", tags=["internal"], dependencies=[Depends(require_internal)])


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    blob_path: str
    content_type: str
    size_bytes: int
    content_hash: str
    version: int
    status: str
    ingestion_status: str
    ingestion_message: str | None
    chunk_count: int
    uploaded_by: int
    uploaded_at: datetime | None
    updated_at: datetime | None
    last_ingested_at: datetime | None


class UploadResult(BaseModel):
    document: DocumentOut
    action: str  # CREATED / UPDATED / UNCHANGED
    ingestion_triggered: bool


class IngestionUpdate(BaseModel):
    ingestion_status: str
    chunk_count: int | None = None
    message: str | None = None


def _ai_url() -> str:
    return os.getenv("AI_SERVICE_URL", "http://ai-assistant-service:8000")


async def trigger_ingestion(names: list[str]) -> None:
    """Fire-and-forget call to ai-assistant-service; it updates the status via the internal API."""
    try:
        r = await call_service("POST", f"{_ai_url()}/internal/ingest", json={"document_names": names},
                               timeout=300, service="ai-assistant-service")
        logger.info("ingestion triggered", extra={"extra_fields": {"documents": names, "status": r.status_code}})
    except Exception as exc:
        logger.warning("ingestion trigger failed", extra={"extra_fields": {"error": str(exc)}})


@router.post("", response_model=UploadResult, status_code=201)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), ingest: bool = Query(True),
                 user: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    name = safe_name(file.filename)
    data = await file.read()
    content_type = validate(name, file.content_type, data)
    digest = hashlib.sha256(data).hexdigest()

    doc = (await session.execute(select(Document).where(Document.name == name))).scalar_one_or_none()
    if doc and doc.status == "ACTIVE" and doc.content_hash == digest:
        return UploadResult(document=DocumentOut.model_validate(doc), action="UNCHANGED", ingestion_triggered=False)

    version = (doc.version + 1) if doc else 1
    url = await blob_store.upload(name, data, content_type, metadata={
        "content_hash": digest, "version": str(version), "uploaded_by": str(user.user_id),
        "original_name": (file.filename or name)[:200]})
    if doc:
        doc.blob_url, doc.content_type, doc.size_bytes, doc.content_hash = url, content_type, len(data), digest
        doc.version, doc.status, doc.uploaded_by = version, "ACTIVE", user.user_id
        doc.ingestion_status, doc.ingestion_message = ("QUEUED" if ingest else "PENDING"), None
        action = "UPDATED"
    else:
        doc = Document(name=name, blob_path=name, blob_url=url, content_type=content_type, size_bytes=len(data),
                       content_hash=digest, version=1, uploaded_by=user.user_id,
                       ingestion_status="QUEUED" if ingest else "PENDING")
        session.add(doc)
        action = "CREATED"
    await session.commit()
    await session.refresh(doc)
    if ingest:
        background.add_task(trigger_ingestion, [name])
    return UploadResult(document=DocumentOut.model_validate(doc), action=action, ingestion_triggered=ingest)


@router.get("", response_model=list[DocumentOut])
async def list_documents(_: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session),
                         include_deleted: bool = False):
    q = select(Document).order_by(Document.name)
    if not include_deleted:
        q = q.where(Document.status == "ACTIVE")
    return (await session.execute(q)).scalars().all()


@router.get("/blobs")
async def list_blobs(_: CurrentUser = Depends(require_admin)):
    """Live listing of the Azure Blob container (evidence for the demo)."""
    return {"container": blob_store.container, "blobs": await blob_store.list()}


@router.get("/{name}", response_model=DocumentOut)
async def get_document(name: str, _: CurrentUser = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    doc = (await session.execute(select(Document).where(Document.name == name))).scalar_one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@router.delete("/{name}", status_code=204)
async def delete_document(name: str, _: CurrentUser = Depends(require_admin),
                          session: AsyncSession = Depends(get_session)):
    doc = (await session.execute(select(Document).where(Document.name == name))).scalar_one_or_none()
    if doc is None or doc.status == "DELETED":
        raise HTTPException(404, "Document not found")
    await blob_store.delete(doc.blob_path)
    doc.status, doc.ingestion_status, doc.chunk_count = "DELETED", "REMOVED", 0
    await session.commit()
    # remove the document's vectors so the assistant can no longer cite it
    try:
        await call_service("POST", f"{_ai_url()}/internal/ingest/remove", json={"document_names": [name]},
                           service="ai-assistant-service")
    except Exception as exc:
        logger.warning("vector removal failed", extra={"extra_fields": {"error": str(exc)}})


@router.post("/{name}/ingest", response_model=DocumentOut)
async def reingest(name: str, background: BackgroundTasks, _: CurrentUser = Depends(require_admin),
                   session: AsyncSession = Depends(get_session)):
    doc = (await session.execute(select(Document).where(Document.name == name, Document.status == "ACTIVE"))).scalar_one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found")
    doc.ingestion_status = "QUEUED"
    await session.commit()
    background.add_task(trigger_ingestion, [name])
    return doc


# ---- Internal --------------------------------------------------------------------
@internal.get("", response_model=list[DocumentOut])
async def internal_list(session: AsyncSession = Depends(get_session)):
    return (await session.execute(select(Document).where(Document.status == "ACTIVE"))).scalars().all()


@internal.patch("/{name}/ingestion", response_model=DocumentOut)
async def internal_ingestion_update(name: str, body: IngestionUpdate, session: AsyncSession = Depends(get_session)):
    doc = (await session.execute(select(Document).where(Document.name == name))).scalar_one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found")
    doc.ingestion_status, doc.ingestion_message = body.ingestion_status, body.message
    if body.chunk_count is not None:
        doc.chunk_count = body.chunk_count
    if body.ingestion_status == "INGESTED":
        doc.last_ingested_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(doc)
    return doc
