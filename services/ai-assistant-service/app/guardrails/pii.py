"""Input guardrail A: PII detection and masking.

Masks card numbers (Luhn-validated), Aadhaar-style IDs (Verhoeff-validated or formatted
4-4-4), phone numbers, e-mail addresses and PAN numbers BEFORE text reaches the model,
the logs or the database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
AADHAAR_FMT_RE = re.compile(r"(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)")
TWELVE_RE = re.compile(r"(?<!\d)[2-9]\d{11}(?!\d)")
PHONE_RE = re.compile(r"(?<![\d+])(?:\+91[ -]?|0091[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)"
                      r"|(?<![\d+])\+\d{1,3}[ -]?\d{2,4}[ -]?\d{3,4}[ -]?\d{3,4}(?!\d)")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

# Verhoeff tables (Aadhaar check digit)
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def luhn_valid(num: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


@dataclass
class MaskResult:
    text: str
    found: dict[str, int] = field(default_factory=dict)

    @property
    def masked(self) -> bool:
        return bool(self.found)


def mask_pii(text: str) -> MaskResult:
    found: dict[str, int] = {}

    def bump(kind: str) -> None:
        found[kind] = found.get(kind, 0) + 1

    def email(m):
        bump("EMAIL")
        return "[EMAIL_REDACTED]"

    def card(m):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn_valid(digits):
            bump("CARD_NUMBER")
            return f"[CARD ****{digits[-4:]}]"
        return m.group()

    def aadhaar_fmt(m):
        bump("AADHAAR")
        return "[AADHAAR_REDACTED]"

    def aadhaar_plain(m):
        if verhoeff_valid(m.group()):
            bump("AADHAAR")
            return "[AADHAAR_REDACTED]"
        return m.group()

    def phone(m):
        bump("PHONE")
        return "[PHONE_REDACTED]"

    def pan(m):
        bump("PAN")
        return "[PAN_REDACTED]"

    out = EMAIL_RE.sub(email, text)
    out = CARD_RE.sub(card, out)
    out = AADHAAR_FMT_RE.sub(aadhaar_fmt, out)
    out = TWELVE_RE.sub(aadhaar_plain, out)
    out = PHONE_RE.sub(phone, out)
    out = PAN_RE.sub(pan, out)
    return MaskResult(out, found)
