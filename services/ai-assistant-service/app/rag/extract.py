"""Text extraction that preserves page numbers where the format has them.

PDF  -> one entry per physical page (pypdf).
DOCX -> pages split on explicit page breaks / rendered page breaks (Word stores no
        fixed pagination, so this is the closest faithful approximation).
TXT  -> pages split on form-feed (\\f) characters, or on lines like '=== Page 3 ==='; else page 1.
"""
from __future__ import annotations

import io
import re

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from pypdf import PdfReader

PAGE_MARKER = re.compile(r"^\s*=+\s*page\s+(\d+)\s*=+\s*$", re.I | re.M)


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pdf(data: bytes) -> list[tuple[int, str]]:
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        txt = _clean(page.extract_text() or "")
        if txt:
            pages.append((i, txt))
    return pages


def extract_docx(data: bytes) -> list[tuple[int, str]]:
    doc = DocxDocument(io.BytesIO(data))
    pages: list[list[str]] = [[]]
    body = doc.element.body
    for block in body.iterchildren():
        if block.tag == qn("w:p"):
            text_parts = []
            for node in block.iter():
                if node.tag == qn("w:t") and node.text:
                    text_parts.append(node.text)
                elif node.tag == qn("w:tab"):
                    text_parts.append("\t")
                elif (node.tag == qn("w:br") and node.get(qn("w:type")) == "page") or node.tag == qn("w:lastRenderedPageBreak"):
                    if text_parts:
                        pages[-1].append("".join(text_parts))
                        text_parts = []
                    if pages[-1]:
                        pages.append([])
            if text_parts:
                pages[-1].append("".join(text_parts))
        elif block.tag == qn("w:tbl"):
            for row in block.iter(qn("w:tr")):
                cells = ["".join(t.text or "" for t in cell.iter(qn("w:t"))) for cell in row.iter(qn("w:tc"))]
                pages[-1].append(" | ".join(c.strip() for c in cells))
    return [(i, _clean("\n".join(p))) for i, p in enumerate(pages, start=1) if _clean("\n".join(p))]


def extract_txt(data: bytes) -> list[tuple[int, str]]:
    text = data.decode("utf-8", errors="replace")
    if "\f" in text:
        parts = text.split("\f")
        return [(i, _clean(p)) for i, p in enumerate(parts, start=1) if _clean(p)]
    markers = list(PAGE_MARKER.finditer(text))
    if markers:
        out = []
        for idx, m in enumerate(markers):
            end = markers[idx + 1].start() if idx + 1 < len(markers) else len(text)
            body = _clean(text[m.end():end])
            if body:
                out.append((int(m.group(1)), body))
        return out
    return [(1, _clean(text))] if _clean(text) else []


def extract_pages(name: str, data: bytes) -> list[tuple[int, str]]:
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        return extract_pdf(data)
    if ext == "docx":
        return extract_docx(data)
    if ext == "txt":
        return extract_txt(data)
    raise ValueError(f"Unsupported document type: {name}")
