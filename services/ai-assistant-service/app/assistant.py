"""AI Assistant orchestration for /ai/chat (RAG policy Q&A) and /ai/explain-transactions
(function calling). Order of controls on every request:

  rate limit -> input size limit -> PII masking -> injection block -> scope/intent check
  -> (RAG: embed, top-k, threshold; NO model call if nothing relevant)
  -> model call (versioned prompts) -> JSON schema validation -> citation validation
  -> output redaction -> disclaimer -> audit log (+ escalation when needed)
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone

from app.config import Settings, settings
from app.core.errors import AppError
from app.core.security import CurrentUser
from app.governance import AIContext, PerUserRateLimiter, escalate, guardrail_event, make_recorder, write_audit
from app.guardrails.injection import detect_injection
from app.guardrails.output import (DISCLAIMER, NOT_FOUND_MESSAGE, PolicyAnswer, parse_json_model, redact_output,
                                   validate_citations)
from app.guardrails.pii import mask_pii
from app.guardrails.scope import classify
from app.llm.azure_client import (AzureOpenAIClient, ContentFilteredError, LLMNotConfiguredError,
                                  LLMUnavailableError)
from app.models import ChatMessage
from app.prompts import load
from app.rag.retriever import build_context, retrieve
from app.rag.vector_store import VectorStore
from app.schemas import ChatRequest, ChatResponse, Confidence, ExplainRequest, Source, ToolCallInfo, TokenUsage
from app.tools import transactions as tx_tools

logger = logging.getLogger("assistant")


def load_refusals(stem: str = "refusal_prompt_v1") -> tuple[str, dict[str, str]]:
    tpl = load(stem)
    sections = dict(re.findall(r"^\[([A-Z_]+)\]\s*\n(.+?)(?=^\[[A-Z_]+\]|\Z)", tpl.text, flags=re.M | re.S))
    return tpl.ref, {k: v.strip() for k, v in sections.items()}


class Assistant:
    def __init__(self, store: VectorStore, session_factory, cfg: Settings | None = None,
                 base_llm: AzureOpenAIClient | None = None):
        self.cfg = cfg or settings
        self.store = store
        self.sf = session_factory
        self.base_llm = base_llm or AzureOpenAIClient(self.cfg)
        self.limiter = PerUserRateLimiter(self.cfg.rate_limit_per_minute)

    def llm_for(self, user_id: int | None) -> AzureOpenAIClient:
        """Per-request wrapper (own usage recorder) sharing one underlying HTTP client/pool.
        If Azure is not configured, the first call raises LLMNotConfiguredError (clear setup error)."""
        if self.base_llm._client is None and self.cfg.azure_openai_configured:
            _ = self.base_llm.client
        return AzureOpenAIClient(self.cfg, recorder=make_recorder(self.sf, user_id), client=self.base_llm._client)

    # ------------------------------------------------------------------ helpers
    def _response(self, ctx: AIContext, status: str, answer: str, conversation_id: str, **extra) -> ChatResponse:
        return ChatResponse(status=status, answer=answer, usage=TokenUsage(**ctx.usage.as_dict()),
                            prompt_versions=ctx.prompt_versions, model_deployment=ctx.model_deployment,
                            guardrails=ctx.guardrails, disclaimer=DISCLAIMER, conversation_id=conversation_id,
                            correlation_id=ctx.correlation_id, created_at=datetime.now(timezone.utc), **extra)

    async def _finish(self, ctx: AIContext, user: CurrentUser, conversation_id: str, resp: ChatResponse) -> ChatResponse:
        await write_audit(self.sf, ctx, resp.status)
        async with self.sf() as s:
            s.add(ChatMessage(user_id=user.user_id, conversation_id=conversation_id, role="user",
                              content=ctx.masked_question, meta={"endpoint": ctx.endpoint}))
            s.add(ChatMessage(user_id=user.user_id, conversation_id=conversation_id, role="assistant",
                              content=resp.answer, meta={"status": resp.status,
                                                         "sources": [x.model_dump() for x in resp.sources],
                                                         "usage": resp.usage.model_dump(),
                                                         "tool_calls": [t.model_dump() for t in resp.tool_calls]}))
            await s.commit()
        return resp

    async def _preflight(self, ctx: AIContext, user: CurrentUser, question: str, conversation_id: str):
        """Returns (masked_question, scope) or a finished ChatResponse."""
        allowed, retry = self.limiter.allow(user.user_id)
        if not allowed:
            ctx.masked_question = mask_pii(question[: self.cfg.max_input_chars]).text
            ctx.guardrails["rate_limit"] = "EXCEEDED"
            await write_audit(self.sf, ctx, "RATE_LIMITED")
            raise AppError(429, "AI_RATE_LIMITED",
                           f"AI assistant limit is {self.cfg.rate_limit_per_minute} requests per minute. "
                           f"Try again in {retry} seconds.", {"retry_after_seconds": retry})
        if len(question) > self.cfg.max_input_chars:
            ctx.masked_question = mask_pii(question[: self.cfg.max_input_chars]).text + " …[truncated for log]"
            ctx.guardrails["input_size"] = {"chars": len(question), "limit": self.cfg.max_input_chars}
            await write_audit(self.sf, ctx, "REJECTED")
            raise AppError(422, "INPUT_TOO_LONG",
                           f"Your question is {len(question)} characters. The limit is {self.cfg.max_input_chars}.")

        masked = mask_pii(question)
        ctx.masked_question = masked.text
        ctx.guardrails["pii"] = masked.found or {}
        if masked.masked:
            await guardrail_event(self.sf, ctx, "PII_MASKING", "MASKED",
                                  "Masked: " + ", ".join(f"{k}x{v}" for k, v in masked.found.items()))

        inj = detect_injection(masked.text)
        ctx.guardrails["prompt_injection"] = inj.rules or "none"
        if inj.detected:
            await guardrail_event(self.sf, ctx, "PROMPT_INJECTION", "BLOCKED", "Rules: " + ", ".join(inj.rules))
            ref, refusals = load_refusals()
            ctx.prompt_versions.append(ref)
            return self._response(ctx, "BLOCKED", refusals["PROMPT_INJECTION"], conversation_id)

        scope = classify(masked.text)
        ctx.guardrails["scope"] = scope.intent
        return masked.text, scope

    async def _refuse(self, ctx: AIContext, intent: str, reason: str, conversation_id: str) -> ChatResponse:
        ref, refusals = load_refusals()
        ctx.prompt_versions.append(ref)
        await guardrail_event(self.sf, ctx, "SCOPE_CHECK", "REFUSED", f"{intent}: {reason}")
        return self._response(ctx, "REFUSED", refusals.get(intent, refusals["OUT_OF_SCOPE"]), conversation_id)

    async def _human(self, ctx: AIContext, conversation_id: str, reason: str = "USER_REQUEST") -> ChatResponse:
        await escalate(self.sf, ctx, reason)
        ref, refusals = load_refusals()
        ctx.prompt_versions.append(ref)
        msg = refusals["HUMAN_ESCALATION"].replace("{reference}", ctx.correlation_id[:8].upper())
        return self._response(ctx, "ESCALATED", msg, conversation_id,
                              escalation={"reason": reason, "reference": ctx.correlation_id[:8].upper()})

    async def _llm_error(self, ctx: AIContext, user, conversation_id: str, exc: Exception) -> ChatResponse:
        if isinstance(exc, ContentFilteredError):
            await guardrail_event(self.sf, ctx, "CONTENT_FILTER", "FILTERED", str(exc))
            ref, refusals = load_refusals()
            ctx.prompt_versions.append(ref)
            return await self._finish(ctx, user, conversation_id,
                                      self._response(ctx, "FILTERED", refusals["CONTENT_FILTER"], conversation_id))
        await write_audit(self.sf, ctx, "ERROR")
        if isinstance(exc, LLMNotConfiguredError):
            raise AppError(503, "AI_NOT_CONFIGURED", str(exc))
        raise AppError(503, "AI_UNAVAILABLE", "The AI assistant is temporarily unavailable. Please try again shortly.")

    # ------------------------------------------------------------------ /ai/chat
    async def chat(self, user: CurrentUser, req: ChatRequest) -> ChatResponse:
        conversation_id = req.conversation_id or uuid.uuid4().hex
        ctx = AIContext(user_id=user.user_id, endpoint="/ai/chat")
        pre = await self._preflight(ctx, user, req.question, conversation_id)
        if isinstance(pre, ChatResponse):
            return await self._finish(ctx, user, conversation_id, pre)
        question, scope = pre

        if scope.intent == "HUMAN_ESCALATION":
            return await self._finish(ctx, user, conversation_id, await self._human(ctx, conversation_id))
        if not scope.allowed:
            return await self._finish(ctx, user, conversation_id,
                                      await self._refuse(ctx, scope.intent, scope.reason, conversation_id))
        if scope.intent == "TRANSACTION_EXPLAIN":
            if user.role != "CUSTOMER":
                return await self._finish(ctx, user, conversation_id,
                                          await self._refuse(ctx, "OTHER_CUSTOMER_DATA", "admin has no own transactions",
                                                             conversation_id))
            return await self._explain(user, ExplainRequest(question=req.question, conversation_id=conversation_id),
                                       ctx=ctx, masked_question=question)
        try:
            return await self._policy_answer(ctx, user, question, conversation_id)
        except (ContentFilteredError, LLMNotConfiguredError, LLMUnavailableError) as exc:
            return await self._llm_error(ctx, user, conversation_id, exc)

    async def _policy_answer(self, ctx: AIContext, user: CurrentUser, question: str, conversation_id: str,
                             **overrides) -> ChatResponse:
        cfg = self.cfg
        top_k = overrides.get("top_k", cfg.top_k)
        threshold = overrides.get("threshold", cfg.similarity_threshold)
        llm = self.llm_for(user.user_id)
        retrieval = await retrieve(question, llm, self.store, top_k, threshold)
        ctx.add_usage(retrieval.usage)
        ctx.guardrails["retrieval"] = {"top_k": top_k, "threshold": threshold,
                                       "scores": [round(s, 4) for s in retrieval.all_scores],
                                       "passed": len(retrieval.hits)}
        conf = Confidence(retrieval_top_score=round(retrieval.top_score, 4), threshold=threshold)
        if not retrieval.found:
            # Grounding rule: nothing relevant retrieved -> do NOT call the chat model to guess.
            ctx.guardrails["grounding"] = "NO_RELEVANT_CONTEXT"
            conf.level = "NONE"
            return await self._finish(ctx, user, conversation_id,
                                      self._response(ctx, "NOT_FOUND", NOT_FOUND_MESSAGE, conversation_id,
                                                     confidence=conf))

        system = load("system_prompt_v1")
        qa = load("policy_qa_v1")
        ctx.prompt_versions += [system.ref, qa.ref]
        context, used = build_context(retrieval.hits, cfg.max_context_tokens)
        messages = [{"role": "system", "content": system.render()},
                    {"role": "user", "content": qa.render(context=context, question=question)}]
        result = await llm.chat(messages, purpose="policy_qa", temperature=overrides.get("temperature", cfg.temperature),
                                top_p=cfg.top_p, max_tokens=cfg.max_output_tokens, json_mode=True)
        ctx.add_usage(result.usage, result.deployment)
        try:
            parsed: PolicyAnswer = parse_json_model(result.content, PolicyAnswer)
        except ValueError as exc:
            # one repair attempt, then fail safe
            messages += [result.raw_message, {"role": "user", "content":
                         "Your previous reply was not valid JSON for the required schema. Reply again with ONLY the JSON object."}]
            retry = await llm.chat(messages, purpose="policy_qa_repair", temperature=0.0, top_p=cfg.top_p,
                                   max_tokens=cfg.max_output_tokens, json_mode=True)
            ctx.add_usage(retry.usage, retry.deployment)
            try:
                parsed = parse_json_model(retry.content, PolicyAnswer)
            except ValueError:
                ctx.guardrails["schema_validation"] = f"FAILED: {str(exc)[:120]}"
                return await self._finish(ctx, user, conversation_id, self._response(
                    ctx, "ERROR", "I could not produce a reliable answer. Please rephrase or contact the bank.",
                    conversation_id, confidence=conf))
        ctx.guardrails["schema_validation"] = "PASSED"
        conf.model_self_reported = parsed.confidence

        sources = validate_citations(parsed, used)
        ctx.sources = sources
        dropped = len(parsed.sources) - len(sources)
        if dropped:
            await guardrail_event(self.sf, ctx, "CITATION_VALIDATION", "REMOVED",
                                  f"{dropped} citation(s) did not match retrieved chunks")
        if not parsed.answer_found or not sources:
            # "No source means no answer"
            ctx.guardrails["grounding"] = "UNGROUNDED_ANSWER_SUPPRESSED" if parsed.answer_found else "MODEL_NOT_FOUND"
            conf.level = "NONE"
            return await self._finish(ctx, user, conversation_id, self._response(
                ctx, "NOT_FOUND", NOT_FOUND_MESSAGE, conversation_id, confidence=conf))
        ctx.guardrails["grounding"] = "GROUNDED"

        answer, actions = redact_output(parsed.answer)
        if actions:
            await guardrail_event(self.sf, ctx, "OUTPUT_LEAKAGE", "REDACTED", ", ".join(sorted(set(actions))))
        margin = retrieval.top_score - threshold
        conf.level = ("LOW" if parsed.confidence < cfg.escalation_confidence else
                      "HIGH" if parsed.confidence >= 0.75 and margin >= 0.05 else "MEDIUM")
        escalation = None
        if conf.level == "LOW":
            await escalate(self.sf, ctx, "LOW_CONFIDENCE")
            escalation = {"reason": "LOW_CONFIDENCE", "reference": ctx.correlation_id[:8].upper(),
                          "message": "Confidence is low, so this question has been flagged for review by bank staff."}
        return await self._finish(ctx, user, conversation_id, self._response(
            ctx, "ANSWERED", answer, conversation_id, sources=[Source(**s) for s in sources], confidence=conf,
            escalation=escalation))

    # ------------------------------------------------------- /ai/explain-transactions
    async def explain(self, user: CurrentUser, req: ExplainRequest) -> ChatResponse:
        return await self._explain(user, req)

    async def _explain(self, user: CurrentUser, req: ExplainRequest, ctx: AIContext | None = None,
                       masked_question: str | None = None) -> ChatResponse:
        conversation_id = req.conversation_id or uuid.uuid4().hex
        if ctx is None:
            ctx = AIContext(user_id=user.user_id, endpoint="/ai/explain-transactions")
            pre = await self._preflight(ctx, user, req.question, conversation_id)
            if isinstance(pre, ChatResponse):
                return await self._finish(ctx, user, conversation_id, pre)
            masked_question, scope = pre
            if scope.intent == "HUMAN_ESCALATION":
                return await self._finish(ctx, user, conversation_id, await self._human(ctx, conversation_id))
            if scope.intent in ("ACTION_REQUEST", "OTHER_CUSTOMER_DATA", "INVESTMENT_ADVICE") or (
                    scope.intent == "OUT_OF_SCOPE" and not re.search(r"transaction|spend|payment", masked_question, re.I)):
                return await self._finish(ctx, user, conversation_id,
                                          await self._refuse(ctx, scope.intent, scope.reason, conversation_id))
        else:
            ctx.endpoint = "/ai/chat->explain"

        accounts = await tx_tools.list_user_accounts(user.user_id)
        if req.account_id is not None and req.account_id not in {a["id"] for a in accounts}:
            await guardrail_event(self.sf, ctx, "TOOL_SCOPE", "DENIED", "Requested account not owned by caller")
            await write_audit(self.sf, ctx, "DENIED")
            raise AppError(403, "FORBIDDEN", "You can only ask about your own accounts")
        if not accounts:
            return await self._finish(ctx, user, conversation_id, self._response(
                ctx, "ANSWERED", "You do not have any accounts yet, so there are no transactions to explain.",
                conversation_id))

        system = load("system_prompt_v1")
        tpl = load("transaction_explanation_v1")
        ctx.prompt_versions += [system.ref, tpl.ref]
        account_lines = "\n".join(f"- account_id={a['id']}: {a['account_type']} account XXXX{a['account_number'][-4:]}"
                                  for a in accounts)
        preferred = (f"The customer is asking about account_id={req.account_id}." if req.account_id
                     else "If the customer does not name an account, use the first account listed.")
        messages = [{"role": "system", "content": system.render()},
                    {"role": "system", "content": tpl.render(accounts=account_lines, preferred_account=preferred)},
                    {"role": "user", "content": masked_question}]
        llm = self.llm_for(user.user_id)
        tool_infos: list[ToolCallInfo] = []
        final_text = None
        try:
            for round_no in range(3):
                res = await llm.chat(messages, purpose=f"txn_explain_round{round_no + 1}",
                                     temperature=self.cfg.explain_temperature, top_p=self.cfg.top_p,
                                     max_tokens=self.cfg.max_output_tokens, tools=tx_tools.TOOLS)
                ctx.add_usage(res.usage, res.deployment)
                if not res.tool_calls:
                    final_text = res.content
                    break
                messages.append(res.raw_message)
                for tc in res.tool_calls:
                    info, payload = await self._run_tool(ctx, user, tc)
                    tool_infos.append(info)
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(payload)})
        except (ContentFilteredError, LLMNotConfiguredError, LLMUnavailableError) as exc:
            ctx.tool_calls = [t.model_dump() for t in tool_infos]
            return await self._llm_error(ctx, user, conversation_id, exc)

        ctx.tool_calls = [t.model_dump() for t in tool_infos]
        if not final_text:
            final_text = "I could not complete the explanation. Please try again."
        own_numbers = {a["account_number"] for a in accounts}
        answer, actions = redact_output(final_text, own_numbers)
        if actions:
            await guardrail_event(self.sf, ctx, "OUTPUT_LEAKAGE", "REDACTED", ", ".join(sorted(set(actions))))
        ctx.guardrails["tool_used"] = bool(tool_infos)
        return await self._finish(ctx, user, conversation_id, self._response(
            ctx, "ANSWERED", answer, conversation_id, tool_calls=tool_infos))

    async def _run_tool(self, ctx: AIContext, user: CurrentUser, tc: dict) -> tuple[ToolCallInfo, dict]:
        if tc["name"] not in tx_tools.ALLOWED_TOOLS:
            await guardrail_event(self.sf, ctx, "TOOL_SCOPE", "DENIED", f"Unknown tool requested: {tc['name'][:50]}")
            return ToolCallInfo(name=tc["name"], arguments=tc["arguments"], status="DENIED_UNKNOWN_TOOL"), \
                {"error": "Tool not available"}
        try:
            args = tx_tools.parse_args(tc["arguments"])
            data = await tx_tools.get_recent_transactions(user.user_id, args["account_id"], args["limit"])
            return ToolCallInfo(name=tc["name"], arguments=args, status="EXECUTED", result_count=data["count"]), data
        except tx_tools.ToolAccessDenied as exc:
            await guardrail_event(self.sf, ctx, "TOOL_SCOPE", "DENIED",
                                  f"Model requested an account the user does not own: {tc['arguments'][:60]}")
            return ToolCallInfo(name=tc["name"], arguments=tc["arguments"], status="DENIED_NOT_OWNER"), {"error": str(exc)}
        except tx_tools.ToolInputError as exc:
            return ToolCallInfo(name=tc["name"], arguments=tc["arguments"], status="INVALID_ARGUMENTS"), {"error": str(exc)}
