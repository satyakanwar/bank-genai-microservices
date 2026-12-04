"""Output guardrails: grounding/citation validation, leakage prevention, disclaimer."""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.guardrails.pii import mask_pii

DISCLAIMER = ("AI-generated response for information only. It is not financial advice. "
              "Please verify important details with the bank.")
NOT_FOUND_MESSAGE = "I could not find this information in the bank's documents."
ACCOUNT_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")


class SourceRef(BaseModel):
    document: str = Field(min_length=1, max_length=200)
    page: int = Field(ge=1)


class PolicyAnswer(BaseModel):
    """Structured JSON contract for policy Q&A (validated before returning to the client)."""
    answer: str = Field(min_length=1, max_length=4000)
    sources: list[SourceRef] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    answer_found: bool = True

    @field_validator("answer")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class TransactionExplanation(BaseModel):
    explanation: str = Field(min_length=1, max_length=4000)
    transactions_referenced: int = Field(ge=0, le=50)


def parse_json_model(raw: str | None, model: type[BaseModel]) -> BaseModel:
    if not raw:
        raise ValueError("Empty model response")
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(json)?|```$", "", text, flags=re.M).strip()
    try:
        return model.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Model output failed schema validation: {str(exc)[:200]}") from exc


def validate_citations(answer: PolicyAnswer, retrieved: list[dict]) -> list[dict]:
    """Keep only citations that point to chunks actually retrieved (no fabricated sources)."""
    allowed = {(r["document_name"], int(r["page_number"])): r for r in retrieved}
    valid, seen = [], set()
    for s in answer.sources:
        key = (s.document, s.page)
        if key in allowed and key not in seen:
            seen.add(key)
            r = allowed[key]
            valid.append({"document": s.document, "page": s.page, "chunk_id": r["chunk_id"],
                          "score": round(r["score"], 4), "blob_path": r["blob_path"]})
    return valid


def redact_output(text: str, allowed_account_numbers: set[str] | None = None) -> tuple[str, list[str]]:
    """Mask PII in model output and any 12-digit account number not owned by the caller."""
    actions = []
    masked = mask_pii(text)
    if masked.masked:
        actions.append("PII_MASKED_IN_OUTPUT")
    allowed = allowed_account_numbers or set()

    def acc(m):
        if m.group() in allowed:
            return f"XXXX{m.group()[-4:]}"
        actions.append("FOREIGN_ACCOUNT_REDACTED")
        return "[ACCOUNT_REDACTED]"
    return ACCOUNT_RE.sub(acc, masked.text), actions
