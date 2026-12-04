"""ai_db: audit log, per-call token usage, guardrail events, escalations, chat history,
and the ingestion registry used to avoid duplicate chunks. No unmasked PII is stored."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AuditLog(Base):
    __tablename__ = "ai_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    endpoint: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), index=True)  # ANSWERED/NOT_FOUND/BLOCKED/REFUSED/...
    masked_question: Mapped[str] = mapped_column(Text)
    prompt_versions: Mapped[list] = mapped_column(JSON, default=list)
    model_deployment: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    retrieved_sources: Mapped[list] = mapped_column(JSON, default=list)
    guardrail_outcome: Mapped[dict] = mapped_column(JSON, default=dict)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    escalated: Mapped[bool] = mapped_column(default=False)


class ModelCall(Base):
    """One row per Azure OpenAI API call (chat or embedding), from the response usage field."""
    __tablename__ = "ai_model_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    call_type: Mapped[str] = mapped_column(String(12))  # chat / embedding
    purpose: Mapped[str] = mapped_column(String(40))
    deployment: Mapped[str] = mapped_column(String(100))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    top_p: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="OK")  # OK/RATE_LIMITED/TIMEOUT/FILTERED/ERROR
    retries: Mapped[int] = mapped_column(Integer, default=0)


class GuardrailEvent(Base):
    __tablename__ = "ai_guardrail_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64))
    guardrail: Mapped[str] = mapped_column(String(40), index=True)  # PII_MASKING/PROMPT_INJECTION/SCOPE/...
    action: Mapped[str] = mapped_column(String(20))  # MASKED/BLOCKED/REFUSED/FILTERED/DENIED
    detail: Mapped[str] = mapped_column(String(500))  # never contains raw PII
    masked_input: Mapped[str | None] = mapped_column(Text, nullable=True)


class Escalation(Base):
    __tablename__ = "ai_escalations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(40))  # USER_REQUEST / LOW_CONFIDENCE / CONTENT_FILTER
    masked_question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="OPEN")


class ChatMessage(Base):
    __tablename__ = "ai_chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user / assistant
    content: Mapped[str] = mapped_column(Text)  # masked
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class IngestedDocument(Base):
    """Ingestion registry: which version (content hash) of each blob is in the vector DB."""
    __tablename__ = "ai_ingested_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    blob_path: Mapped[str] = mapped_column(String(300))
    content_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_size_tokens: Mapped[int] = mapped_column(Integer)
    chunk_overlap_tokens: Mapped[int] = mapped_column(Integer)
    embedding_tokens: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="INGESTED")
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
