"""Test doubles: fake Azure OpenAI SDK client, fake Blob reader, fake downstream services."""
from __future__ import annotations

import hashlib
import math
import re
from types import SimpleNamespace

import httpx
import openai

from app.rag.blob_reader import BlobDocument

DIM = 256


def bow_vector(text: str) -> list[float]:
    """Deterministic bag-of-words hashing embedding: similar wording -> high cosine similarity."""
    v = [0.0] * DIM
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if len(w) < 3:
            continue
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def chat_response(content=None, tool_calls=None, finish="stop", prompt_tokens=120, completion_tokens=30):
    tcs = [SimpleNamespace(id=f"call_{i}", function=SimpleNamespace(name=n, arguments=a))
           for i, (n, a) in enumerate(tool_calls or [])] or None
    return SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="tool_calls" if tcs else finish,
                                 message=SimpleNamespace(content=content, tool_calls=tcs))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                              total_tokens=prompt_tokens + completion_tokens))


def _http_error(cls, status, body=None, headers=None):
    req = httpx.Request("POST", "https://example.openai.azure.com/openai/deployments/x/chat/completions")
    return cls("error", response=httpx.Response(status, request=req, headers=headers or {}), body=body)


def rate_limit_error(retry_after="0"):
    return _http_error(openai.RateLimitError, 429, headers={"retry-after": retry_after})


def content_filter_error():
    return _http_error(openai.BadRequestError, 400, body={"code": "content_filter", "message": "filtered",
                                                         "innererror": {"content_filter_result": {"violence": {"filtered": True}}}})


class FakeCompletions:
    def __init__(self):
        self.calls: list[dict] = []
        self.script: list = []  # items: response object, exception instance, or callable(kwargs)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0) if self.script else chat_response(
            '{"answer": "default", "sources": [], "confidence": 0.0, "answer_found": false}')
        if isinstance(item, Exception):
            raise item
        return item(kwargs) if callable(item) else item


class FakeEmbeddings:
    def __init__(self):
        self.calls = 0
        self.errors: list = []

    async def create(self, model, input):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        data = [SimpleNamespace(index=i, embedding=bow_vector(t)) for i, t in enumerate(input)]
        toks = sum(len(t.split()) for t in input)
        return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=toks, total_tokens=toks))


class FakeOpenAI:
    def __init__(self):
        self.completions = FakeCompletions()
        self.chat = SimpleNamespace(completions=self.completions)
        self.embeddings = FakeEmbeddings()


class FakeBlobReader:
    container = "bank-policies"

    def __init__(self, docs: dict[str, bytes]):
        self.docs = dict(docs)

    async def list_names(self):
        return sorted(self.docs)

    async def read(self, name):
        if name not in self.docs:
            return None
        return BlobDocument(name=name, data=self.docs[name], last_modified="2026-12-04T10:00:00+00:00", metadata={})


SAVINGS = ("=== Page 1 ===\nAria Bank Savings Account Terms. The Regular Savings account requires a minimum "
           "monthly average balance of INR 5,000 in metro branches. A non-maintenance charge of INR 250 applies.\n"
           "=== Page 2 ===\nSavings interest is calculated daily and credited quarterly at 3.0 percent per annum.").encode()
DISPUTE = ("Card dispute procedure. Customers must raise a card transaction dispute within 30 days of the "
           "statement date through the app or any branch. Provisional credit is given within 10 working days.").encode()
