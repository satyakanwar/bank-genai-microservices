"""Upload validation: extension, declared content type, magic bytes, size, safe file name."""
from __future__ import annotations

import os
import re

from app.core.errors import AppError

ALLOWED = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    ".txt": {"text/plain"},
}
GENERIC_TYPES = {"application/octet-stream", ""}


def max_bytes() -> int:
    return int(float(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024)


def safe_name(filename: str | None) -> str:
    if not filename:
        raise AppError(422, "INVALID_FILE", "File name is required")
    base = os.path.basename(filename.replace("\\", "/")).strip()
    base = re.sub(r"\s+", "-", base)
    base = re.sub(r"[^A-Za-z0-9._-]", "", base).lower()
    if not base or base.startswith(".") or len(base) > 150:
        raise AppError(422, "INVALID_FILE", "Invalid file name")
    return base


def validate(filename: str, declared_type: str | None, data: bytes) -> str:
    """Returns the canonical content type or raises AppError."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED:
        raise AppError(415, "UNSUPPORTED_FILE_TYPE", "Only PDF, DOCX and TXT files are allowed")
    declared = (declared_type or "").split(";")[0].strip().lower()
    if declared not in ALLOWED[ext] and declared not in GENERIC_TYPES:
        raise AppError(415, "CONTENT_TYPE_MISMATCH", f"Content type '{declared}' does not match {ext}")
    if not data:
        raise AppError(422, "EMPTY_FILE", "The uploaded file is empty")
    if len(data) > max_bytes():
        raise AppError(413, "FILE_TOO_LARGE", f"File exceeds the {max_bytes() // (1024 * 1024)} MB limit")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise AppError(415, "INVALID_FILE_CONTENT", "File content is not a valid PDF")
    if ext == ".docx" and not data.startswith(b"PK\x03\x04"):
        raise AppError(415, "INVALID_FILE_CONTENT", "File content is not a valid DOCX")
    if ext == ".txt":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise AppError(415, "INVALID_FILE_CONTENT", "Text files must be UTF-8 encoded")
    return next(iter(ALLOWED[ext]))
