from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=20000)  # business limit (MAX_INPUT_CHARS) enforced in service
    conversation_id: str | None = Field(default=None, max_length=64)


class ExplainRequest(BaseModel):
    question: str = Field(default="Explain my last three transactions in simple language.", min_length=1,
                          max_length=20000)
    account_id: int | None = None
    conversation_id: str | None = Field(default=None, max_length=64)


class IngestRequest(BaseModel):
    document_names: list[str] | None = None
    force: bool = False


class Source(BaseModel):
    document: str
    page: int
    chunk_id: str | None = None
    score: float | None = None
    blob_path: str | None = None


class Confidence(BaseModel):
    retrieval_top_score: float | None = None   # cosine similarity of the best chunk (measured)
    model_self_reported: float | None = None   # value returned by the model in its JSON (self-assessed)
    threshold: float | None = None
    level: str | None = None                   # HIGH / MEDIUM / LOW derived from the two above


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ToolCallInfo(BaseModel):
    name: str
    arguments: dict | str
    status: str
    result_count: int | None = None


class ChatResponse(BaseModel):
    status: str  # ANSWERED / NOT_FOUND / BLOCKED / REFUSED / ESCALATED / FILTERED / ERROR
    answer: str
    sources: list[Source] = []
    confidence: Confidence | None = None
    usage: TokenUsage = TokenUsage()
    prompt_versions: list[str] = []
    model_deployment: str | None = None
    guardrails: dict = {}
    tool_calls: list[ToolCallInfo] = []
    escalation: dict | None = None
    disclaimer: str
    conversation_id: str
    correlation_id: str
    created_at: datetime
