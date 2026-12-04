from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import deps
from app.core.database import get_session
from app.core.errors import AppError
from app.core.security import CurrentUser, get_current_user, require_admin, require_customer, require_internal
from app.models import ChatMessage
from app.rag.blob_reader import BlobNotConfiguredError
from app.llm.azure_client import LLMNotConfiguredError
from app.schemas import ChatRequest, ChatResponse, ExplainRequest, IngestRequest

logger = logging.getLogger("ai-router")
router = APIRouter(prefix="/ai", tags=["ai"])
internal = APIRouter(prefix="/internal/ingest", tags=["internal"], dependencies=[Depends(require_internal)])
_ingest_lock = asyncio.Lock()  # one ingestion run at a time


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, user: CurrentUser = Depends(get_current_user)):
    """Policy & product Q&A (RAG over Azure Blob documents) with guardrails and audit."""
    return await deps.assistant().chat(user, body)


@router.post("/explain-transactions", response_model=ChatResponse)
async def explain(body: ExplainRequest, user: CurrentUser = Depends(require_customer)):
    """Plain-language explanation of the caller's own recent transactions via function calling."""
    return await deps.assistant().explain(user, body)


@router.get("/history")
async def history(user: CurrentUser = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                  limit: int = Query(50, ge=1, le=200)):
    """The authenticated user's own conversation history (masked text only)."""
    rows = (await session.execute(select(ChatMessage).where(ChatMessage.user_id == user.user_id)
                                  .order_by(desc(ChatMessage.id)).limit(limit))).scalars().all()
    return [{"id": m.id, "conversation_id": m.conversation_id, "role": m.role, "content": m.content,
             "meta": m.meta, "created_at": m.created_at} for m in reversed(rows)]


async def _run_ingest(names: list[str] | None, force: bool) -> dict:
    async with _ingest_lock:
        try:
            report = await deps.ingestor().ingest(names, force=force)
        except BlobNotConfiguredError as exc:
            raise AppError(503, "AZURE_STORAGE_NOT_CONFIGURED", str(exc))
        except LLMNotConfiguredError as exc:
            raise AppError(503, "AI_NOT_CONFIGURED", str(exc))
    return report.as_dict()


@router.post("/ingest")
async def ingest(body: IngestRequest | None = None, _: CurrentUser = Depends(require_admin)):
    """Run or re-run ingestion from Azure Blob Storage. Unchanged documents are skipped;
    changed ones are re-embedded and their outdated vectors removed."""
    body = body or IngestRequest()
    return await _run_ingest(body.document_names, body.force)


@internal.post("")
async def internal_ingest(body: IngestRequest):
    return await _run_ingest(body.document_names, body.force)


@internal.post("/remove")
async def internal_remove(body: IngestRequest):
    if not body.document_names:
        raise HTTPException(422, "document_names required")
    ing = deps.ingestor()
    for n in body.document_names:
        await ing.remove(n)
    return {"removed": body.document_names}
