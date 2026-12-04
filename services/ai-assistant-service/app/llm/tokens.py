"""Local token counting (tiktoken) used for chunking and context budgeting.

Billing numbers always come from the Azure response `usage` field; this is only for
planning (e.g. keeping retrieved context under MAX_CONTEXT_TOKENS).
"""
from __future__ import annotations

from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def encoder():
    # cl100k_base is used by text-embedding-3-* and GPT-4/3.5 family; o200k_base by GPT-4o family.
    # For chunk sizing the difference is small; cl100k_base is a safe, consistent choice.
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(encoder().encode(text or ""))


def encode(text: str) -> list[int]:
    return encoder().encode(text or "")


def decode(tokens: list[int]) -> str:
    return encoder().decode(tokens)
