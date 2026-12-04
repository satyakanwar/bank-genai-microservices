"""ADMIN monitoring: audit logs, token usage + cost estimate, guardrail events,
escalations, vector index statistics, ingestion registry, prompt versions."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import deps, prompts
from app.config import settings
from app.core.database import get_session
from app.core.security import CurrentUser, require_admin
from app.models import AuditLog, Escalation, GuardrailEvent, IngestedDocument, ModelCall

router = APIRouter(prefix="/ai/admin", tags=["ai-admin"], dependencies=[Depends(require_admin)])


def _row(obj) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


@router.get("/audit-logs")
async def audit_logs(session: AsyncSession = Depends(get_session), limit: int = Query(50, le=500),
                     status: str | None = None, user_id: int | None = None):
    q = select(AuditLog).order_by(desc(AuditLog.id)).limit(limit)
    if status:
        q = q.where(AuditLog.status == status)
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    return [_row(r) for r in (await session.execute(q)).scalars().all()]


@router.get("/guardrail-events")
async def guardrail_events(session: AsyncSession = Depends(get_session), limit: int = Query(100, le=500)):
    rows = (await session.execute(select(GuardrailEvent).order_by(desc(GuardrailEvent.id)).limit(limit))).scalars().all()
    summary = (await session.execute(select(GuardrailEvent.guardrail, GuardrailEvent.action, func.count())
                                     .group_by(GuardrailEvent.guardrail, GuardrailEvent.action))).all()
    return {"summary": [{"guardrail": g, "action": a, "count": c} for g, a, c in summary],
            "events": [_row(r) for r in rows]}


@router.get("/escalations")
async def escalations(session: AsyncSession = Depends(get_session), limit: int = Query(100, le=500)):
    return [_row(r) for r in (await session.execute(select(Escalation).order_by(desc(Escalation.id)).limit(limit))).scalars().all()]


@router.get("/usage")
async def usage(session: AsyncSession = Depends(get_session)):
    """Token usage from the Azure `usage` field of every call, plus a cost estimate per 1,000
    questions using the prices configured for YOUR deployment (never assumed)."""
    by = (await session.execute(select(ModelCall.call_type, ModelCall.deployment, func.count(),
                                       func.coalesce(func.sum(ModelCall.prompt_tokens), 0),
                                       func.coalesce(func.sum(ModelCall.completion_tokens), 0),
                                       func.coalesce(func.sum(ModelCall.total_tokens), 0),
                                       func.coalesce(func.avg(ModelCall.latency_ms), 0))
                                .group_by(ModelCall.call_type, ModelCall.deployment))).all()
    outcomes = dict((await session.execute(select(ModelCall.outcome, func.count()).group_by(ModelCall.outcome))).all())
    q_rows = (await session.execute(select(func.count(), func.coalesce(func.sum(AuditLog.prompt_tokens), 0),
                                           func.coalesce(func.sum(AuditLog.completion_tokens), 0),
                                           func.coalesce(func.sum(AuditLog.total_tokens), 0))
                                    .where(AuditLog.endpoint.in_(["/ai/chat", "/ai/chat->explain",
                                                                  "/ai/explain-transactions"])))).one()
    questions, p_tok, c_tok, t_tok = q_rows
    chat_prompt = sum(r[3] for r in by if r[0] == "chat")
    chat_completion = sum(r[4] for r in by if r[0] == "chat")
    query_embed = sum(r[5] for r in by if r[0] == "embedding")
    cost = None
    if settings.price_input_per_1m is not None and settings.price_output_per_1m is not None and questions:
        emb_price = settings.price_embedding_per_1m or 0.0
        total_usd = (chat_prompt * settings.price_input_per_1m + chat_completion * settings.price_output_per_1m
                     + query_embed * emb_price) / 1_000_000
        cost = {"basis_questions": questions, "total_cost_usd_observed": round(total_usd, 6),
                "cost_per_1000_questions_usd": round(total_usd / questions * 1000, 4),
                "prices_used_per_1m_tokens": {"input": settings.price_input_per_1m,
                                              "output": settings.price_output_per_1m, "embedding": emb_price},
                "note": "Includes ingestion embeddings in the total only if run in the same period."}
    return {
        "by_call_type": [{"call_type": r[0], "deployment": r[1], "calls": r[2], "prompt_tokens": r[3],
                          "completion_tokens": r[4], "total_tokens": r[5], "avg_latency_ms": round(float(r[6]), 1)}
                         for r in by],
        "call_outcomes": outcomes,
        "questions": {"count": questions, "prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": t_tok,
                      "avg_tokens_per_question": round(t_tok / questions, 1) if questions else 0},
        "cost_estimate": cost or {"status": "PRICING_NOT_CONFIGURED",
                                  "how_to": "Set AZURE_OPENAI_PRICE_INPUT_PER_1M / _OUTPUT_PER_1M / _EMBEDDING_PER_1M "
                                            "from the Azure OpenAI pricing page for your deployed models and region."},
        "generation_settings": {"temperature_policy_qa": settings.temperature,
                                "temperature_explain": settings.explain_temperature, "top_p": settings.top_p,
                                "max_output_tokens": settings.max_output_tokens,
                                "max_input_chars": settings.max_input_chars},
    }


@router.get("/vector-stats")
async def vector_stats(session: AsyncSession = Depends(get_session)):
    stats = await deps.vector_store().stats()
    reg = (await session.execute(select(IngestedDocument).order_by(IngestedDocument.document_name))).scalars().all()
    stats["registry"] = [_row(r) for r in reg]
    stats["rag_settings"] = {"chunk_size_tokens": settings.chunk_size_tokens,
                             "chunk_overlap_tokens": settings.chunk_overlap_tokens, "top_k": settings.top_k,
                             "similarity_threshold": settings.similarity_threshold,
                             "max_context_tokens": settings.max_context_tokens}
    return stats


@router.get("/prompts")
async def prompt_versions():
    return prompts.available()


@router.get("/overview")
async def overview(session: AsyncSession = Depends(get_session)):
    by_status = dict((await session.execute(select(AuditLog.status, func.count()).group_by(AuditLog.status))).all())
    guard = dict((await session.execute(select(GuardrailEvent.guardrail, func.count()).group_by(GuardrailEvent.guardrail))).all())
    tokens = (await session.execute(select(func.coalesce(func.sum(ModelCall.total_tokens), 0)))).scalar_one()
    esc = (await session.execute(select(func.count()).select_from(Escalation))).scalar_one()
    return {"requests_by_status": by_status, "guardrail_events": guard, "total_tokens": tokens, "escalations": esc,
            "azure_openai_configured": settings.azure_openai_configured,
            "blob_storage_configured": settings.blob_configured}
