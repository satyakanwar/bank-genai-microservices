"""Versioned prompt templates loaded from the prompts/ folder (never hard-coded in Python).

File format:
    # name: policy_qa
    # version: 1.0.0
    # description: ...
    ---
    template text with {placeholders}
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import settings


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    description: str
    text: str
    path: str

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"

    def render(self, **values: str) -> str:
        out = self.text
        for k, v in values.items():
            out = out.replace("{" + k + "}", str(v))
        missing = re.findall(r"\{([a-z_]+)\}", out)
        if missing:
            raise ValueError(f"Prompt {self.ref} missing values for: {sorted(set(missing))}")
        return out


@lru_cache(maxsize=64)
def load(file_stem: str, prompts_dir: str | None = None) -> PromptTemplate:
    path = Path(prompts_dir or settings.prompts_dir) / f"{file_stem}.txt"
    raw = path.read_text(encoding="utf-8")
    header, sep, body = raw.partition("\n---\n")
    if not sep:
        raise ValueError(f"Prompt file {path} has no '---' header separator")
    meta = dict(re.findall(r"^#\s*(\w+):\s*(.+)$", header, flags=re.M))
    if "version" not in meta or "name" not in meta:
        raise ValueError(f"Prompt file {path} must declare name and version")
    return PromptTemplate(name=meta["name"].strip(), version=meta["version"].strip(),
                          description=meta.get("description", "").strip(), text=body.strip(), path=str(path))


def available() -> list[dict]:
    out = []
    for p in sorted(Path(settings.prompts_dir).glob("*.txt")):
        t = load(p.stem)
        out.append({"file": p.name, "name": t.name, "version": t.version, "description": t.description})
    return out
