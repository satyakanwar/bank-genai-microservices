"""Governance helpers: per-request AI context, audit log, model-call recorder,
guardrail events, escalations and per-user rate limiting."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from app.core.logging import correlation_id_var, log_event
from app.llm.azure_client import Usage
from app.models import AuditLog, Escalation, GuardrailEvent, ModelCall

import logging

logger = logging.getLogger("ai-governance")


class PerUserRateLimiter:
    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self.hits: dict[int, deque] = defaultdict(deque)

    def allow(self, user_id: int) -> tuple[bool, int]:
        now = time.monotonic()
        q = self.hits[user_id]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self.limit:
            return False, int(60 - (now - q[0])) + 1
        q.append(now)
        return True, 0


@dataclass
class AIContext:
    """Collects everything the audit log needs for one AI request."""
    user_id: int | None
    endpoint: str
    masked_question: str = ""
    correlation_id: str = field(default_factory=lambda: correlation_id_var.get())
    started: float = field(default_factory=time.perf_counter)
    usage: Usage = field(default_factory=Usage)
    prompt_versions: list[str] = field(default_factory=list)
    model_deployment: str | None = None
    sources: list[dict] = field(default_factory=list)
    guardrails: dict = field(default_factory=dict)
    tool_calls: list[dict] = field(default_factory=list)
    escalated: bool = False

    def add_usage(self, u: Usage, deployment: str | None = None) -> None:
        self.usage = self.usage.add(u)
        if deployment:
            self.model_deployment = deployment

    @property
    def latency_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)


def make_recorder(session_factory, user_id: int | None):
    async def record(row: dict) -> None:
        async with session_factory() as s:
            s.add(ModelCall(correlation_id=correlation_id_var.get(), user_id=user_id,
                            call_type=row.get("call_type", "chat"), purpose=row.get("purpose", ""),
                            deployment=row.get("deployment", ""), prompt_tokens=row.get("prompt_tokens", 0),
                            completion_tokens=row.get("completion_tokens", 0), total_tokens=row.get("total_tokens", 0),
                            latency_ms=row.get("latency_ms", 0), temperature=row.get("temperature"),
                            top_p=row.get("top_p"), max_tokens=row.get("max_tokens"),
                            finish_reason=row.get("finish_reason"), outcome=row.get("outcome", "OK"),
                            retries=row.get("retries", 0)))
            await s.commit()
    return record


async def guardrail_event(session_factory, ctx: AIContext, guardrail: str, action: str, detail: str) -> None:
    ctx.guardrails.setdefault("events", []).append({"guardrail": guardrail, "action": action, "detail": detail})
    async with session_factory() as s:
        s.add(GuardrailEvent(user_id=ctx.user_id, correlation_id=ctx.correlation_id, guardrail=guardrail,
                             action=action, detail=detail[:500], masked_input=ctx.masked_question[:2000]))
        await s.commit()
    log_event(logger, "guardrail triggered", guardrail=guardrail, action=action, detail=detail[:200])


async def escalate(session_factory, ctx: AIContext, reason: str) -> None:
    ctx.escalated = True
    async with session_factory() as s:
        s.add(Escalation(user_id=ctx.user_id, correlation_id=ctx.correlation_id, reason=reason,
                         masked_question=ctx.masked_question[:2000]))
        await s.commit()
    log_event(logger, "escalated to human", reason=reason)


async def write_audit(session_factory, ctx: AIContext, status: str) -> None:
    async with session_factory() as s:
        s.add(AuditLog(user_id=ctx.user_id, correlation_id=ctx.correlation_id, endpoint=ctx.endpoint, status=status,
                       masked_question=ctx.masked_question[:4000], prompt_versions=ctx.prompt_versions,
                       model_deployment=ctx.model_deployment, prompt_tokens=ctx.usage.prompt_tokens,
                       completion_tokens=ctx.usage.completion_tokens, total_tokens=ctx.usage.total_tokens,
                       retrieved_sources=ctx.sources, guardrail_outcome=ctx.guardrails, tool_calls=ctx.tool_calls,
                       latency_ms=ctx.latency_ms, escalated=ctx.escalated))
        await s.commit()
    log_event(logger, "ai audit", endpoint=ctx.endpoint, status=status, user_id=ctx.user_id,
              total_tokens=ctx.usage.total_tokens, prompt_versions=ctx.prompt_versions,
              sources=[f"{x.get('document')}:p{x.get('page')}" for x in ctx.sources], latency_ms=ctx.latency_ms)
