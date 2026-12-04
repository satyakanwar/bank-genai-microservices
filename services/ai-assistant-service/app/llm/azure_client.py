"""Reusable Azure OpenAI client: chat completions + embeddings.

* Credentials/deployments from environment variables only.
* Every call's token usage (from the API `usage` field) and latency are recorded.
* 429 -> honour Retry-After, else exponential back-off with jitter.
* Timeouts / connection errors / 5xx -> retried with back-off.
* Content filter (HTTP 400 code=content_filter, or finish_reason=content_filter) -> ContentFilteredError.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import openai
from openai import AsyncAzureOpenAI

from app.config import Settings, settings

logger = logging.getLogger("azure-openai")


class LLMNotConfiguredError(Exception):
    pass


class LLMUnavailableError(Exception):
    """Retries exhausted (rate limit, timeout, service error)."""


class ContentFilteredError(Exception):
    def __init__(self, message: str, categories: dict | None = None) -> None:
        super().__init__(message)
        self.categories = categories or {}


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "Usage") -> "Usage":
        return Usage(self.prompt_tokens + other.prompt_tokens, self.completion_tokens + other.completion_tokens,
                     self.total_tokens + other.total_tokens)

    def as_dict(self) -> dict:
        return {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
                "total_tokens": self.total_tokens}


@dataclass
class ChatResult:
    content: str | None
    tool_calls: list[dict]
    finish_reason: str | None
    usage: Usage
    latency_ms: int
    deployment: str
    raw_message: dict = field(default_factory=dict)


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    usage: Usage
    latency_ms: int
    deployment: str


Recorder = Callable[[dict], Awaitable[None]]


def _filter_categories(exc: Exception) -> dict:
    body = getattr(exc, "body", None) or {}
    try:
        inner = body.get("innererror", {}) if isinstance(body, dict) else {}
        return inner.get("content_filter_result", {}) or {}
    except Exception:
        return {}


def _is_content_filter(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    body = getattr(exc, "body", None)
    text = str(exc).lower()
    return code == "content_filter" or (isinstance(body, dict) and body.get("code") == "content_filter") \
        or "content_filter" in text or "content management policy" in text


class AzureOpenAIClient:
    def __init__(self, cfg: Settings | None = None, recorder: Recorder | None = None,
                 client: Any | None = None) -> None:
        self.cfg = cfg or settings
        self.recorder = recorder
        self._client = client

    @property
    def client(self) -> AsyncAzureOpenAI:
        if self._client is None:
            if not self.cfg.azure_openai_configured:
                raise LLMNotConfiguredError(
                    "Azure OpenAI is not configured. Set AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, "
                    "AZURE_OPENAI_API_VERSION, AZURE_OPENAI_CHAT_DEPLOYMENT and AZURE_OPENAI_EMBEDDING_DEPLOYMENT.")
            self._client = AsyncAzureOpenAI(azure_endpoint=self.cfg.azure_endpoint, api_key=self.cfg.azure_api_key,
                                            api_version=self.cfg.azure_api_version,
                                            timeout=self.cfg.request_timeout, max_retries=0)
        return self._client

    async def _record(self, **row) -> None:
        if self.recorder:
            try:
                await self.recorder(row)
            except Exception:
                logger.exception("failed to record model call")

    def _delay(self, attempt: int, exc: Exception | None) -> float:
        """Honour Azure's Retry-After headers on 429; otherwise exponential back-off with jitter."""
        resp = getattr(exc, "response", None)
        headers = getattr(resp, "headers", None) or {}
        try:
            if headers.get("retry-after-ms"):
                return min(float(headers["retry-after-ms"]) / 1000, 60)
            if headers.get("retry-after"):
                return min(float(headers["retry-after"]), 60)
        except (TypeError, ValueError):
            pass
        return min(self.cfg.backoff_base * (2 ** attempt) + random.uniform(0, 0.5), 30)

    async def _with_retries(self, fn, *, call_type: str, purpose: str, deployment: str, params: dict):
        attempt = 0
        start = time.perf_counter()
        while True:
            try:
                result = await fn()
                return result, attempt, int((time.perf_counter() - start) * 1000)
            except openai.BadRequestError as exc:
                if _is_content_filter(exc):
                    await self._record(call_type=call_type, purpose=purpose, deployment=deployment, outcome="FILTERED",
                                       retries=attempt, latency_ms=int((time.perf_counter() - start) * 1000), **params)
                    raise ContentFilteredError("Input was blocked by the Azure OpenAI content filter",
                                               _filter_categories(exc))
                raise
            except (openai.RateLimitError, openai.APITimeoutError, openai.APIConnectionError,
                    openai.InternalServerError) as exc:
                outcome = {openai.RateLimitError: "RATE_LIMITED", openai.APITimeoutError: "TIMEOUT"}.get(type(exc), "ERROR")
                if attempt >= self.cfg.max_retries:
                    await self._record(call_type=call_type, purpose=purpose, deployment=deployment, outcome=outcome,
                                       retries=attempt, latency_ms=int((time.perf_counter() - start) * 1000), **params)
                    raise LLMUnavailableError(f"Azure OpenAI unavailable after {attempt + 1} attempts ({outcome})") from exc
                delay = self._delay(attempt, exc)
                logger.warning("azure openai retry", extra={"extra_fields": {"outcome": outcome, "attempt": attempt + 1,
                                                                             "delay_s": round(delay, 2)}})
                await asyncio.sleep(delay)
                attempt += 1

    async def chat(self, messages: list[dict], *, purpose: str, temperature: float | None = None,
                   top_p: float | None = None, max_tokens: int | None = None, tools: list[dict] | None = None,
                   tool_choice: str | dict | None = None, json_mode: bool = False) -> ChatResult:
        cfg = self.cfg
        params = {"temperature": cfg.temperature if temperature is None else temperature,
                  "top_p": cfg.top_p if top_p is None else top_p,
                  "max_tokens": max_tokens or cfg.max_output_tokens}
        kwargs: dict[str, Any] = {"model": cfg.chat_deployment, "messages": messages, **params}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice or "auto"
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        resp, retries, latency = await self._with_retries(
            lambda: self.client.chat.completions.create(**kwargs), call_type="chat", purpose=purpose,
            deployment=cfg.chat_deployment, params=params)
        choice = resp.choices[0] if resp.choices else None
        u = resp.usage
        usage = Usage(u.prompt_tokens, u.completion_tokens, u.total_tokens) if u else Usage()
        finish = choice.finish_reason if choice else None
        await self._record(call_type="chat", purpose=purpose, deployment=cfg.chat_deployment, retries=retries,
                           latency_ms=latency, finish_reason=finish, outcome="FILTERED" if finish == "content_filter" else "OK",
                           **usage.as_dict(), **params)
        logger.info("chat completion", extra={"extra_fields": {"purpose": purpose, **usage.as_dict(),
                                                               "latency_ms": latency, "finish_reason": finish}})
        if finish == "content_filter":
            raise ContentFilteredError("Response was filtered by the Azure OpenAI content filter")
        msg = choice.message
        tool_calls = [{"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
                      for tc in (msg.tool_calls or [])]
        raw = {"role": "assistant", "content": msg.content}
        if msg.tool_calls:
            raw["tool_calls"] = [{"id": tc.id, "type": "function",
                                  "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                 for tc in msg.tool_calls]
        return ChatResult(msg.content, tool_calls, finish, usage, latency, cfg.chat_deployment, raw)

    async def embed(self, texts: list[str], *, purpose: str) -> EmbeddingResult:
        cfg = self.cfg
        resp, retries, latency = await self._with_retries(
            lambda: self.client.embeddings.create(model=cfg.embedding_deployment, input=texts),
            call_type="embedding", purpose=purpose, deployment=cfg.embedding_deployment, params={})
        u = resp.usage
        usage = Usage(u.prompt_tokens, 0, u.total_tokens) if u else Usage()
        await self._record(call_type="embedding", purpose=purpose, deployment=cfg.embedding_deployment,
                           retries=retries, latency_ms=latency, **usage.as_dict())
        vectors = [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
        return EmbeddingResult(vectors, usage, latency, cfg.embedding_deployment)
