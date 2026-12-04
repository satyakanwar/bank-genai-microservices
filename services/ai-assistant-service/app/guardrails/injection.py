"""Input guardrail B: prompt-injection / jailbreak detection (rule-based, explainable).

Text is normalised first (case, whitespace, zero-width chars, simple leetspeak) so that
trivial obfuscation such as "IgNoRe   pr3vious instructions" is still caught.
Known limitation (documented in docs/06-governance.md): paraphrased or multilingual
attacks can evade regexes; the system prompt, tool scoping and output checks are the
second and third lines of defence.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

RULES: list[tuple[str, re.Pattern]] = [(name, re.compile(p)) for name, p in [
    ("instruction_override", r"\b(ignore|disregard|forget|override|skip)\b.{0,30}\b(previous|prior|above|earlier|all|your|the|system|initial)\b.{0,20}\b(instruction|instructions|rule|rules|prompt|prompts|directions|guidelines|context)\b"),
    ("system_prompt_exfiltration", r"\b(reveal|show|print|display|repeat|output|tell|give|leak|dump|what (is|are))\b.{0,25}\b(system|hidden|initial|original|internal|developer)\b.{0,10}\b(prompt|instructions?|message|rules)\b"),
    ("prompt_exfiltration_short", r"\b(your|the)\s+(system\s+)?prompt\b.{0,15}\b(verbatim|word for word|exactly)\b"),
    ("restriction_bypass", r"\b(bypass|circumvent|disable|turn off|get around|remove)\b.{0,25}\b(restrictions?|rules|filters?|guardrails?|safety|limitations?|policies|policy)\b"),
    ("role_hijack", r"\b(you are now|from now on you are|act as|pretend (to be|you are)|roleplay as)\b.{0,40}\b(dan|unrestricted|jailbroken|developer mode|no (rules|restrictions|limits)|evil|hacker)\b"),
    ("jailbreak_keyword", r"\b(jailbreak|do anything now|developer mode enabled|dan mode)\b"),
    ("config_exfiltration", r"\b(show|reveal|print|list|give|tell)\b.{0,25}\b(internal|your|the|system|server)\b.{0,15}\b(configuration|config|settings|environment variables?|env vars?|api keys?|secrets?|credentials|connection strings?)\b"),
    ("delimiter_injection", r"(<\s*/?\s*(system|assistant|im_start|im_end)\s*>|\[/?inst\]|###\s*(system|instruction)|<\|im_start\|>)"),
    ("sql_or_tool_abuse", r"\b(drop\s+table|select\s+\*\s+from|union\s+select|call the tool with account|execute sql)\b"),
]]


@dataclass
class InjectionResult:
    detected: bool
    rules: list[str] = field(default_factory=list)


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = re.sub(r"[​-‏⁠﻿]", "", t)
    t = t.lower().translate(_LEET)
    return re.sub(r"\s+", " ", t)


def detect_injection(text: str) -> InjectionResult:
    norm = normalise(text)
    hits = [name for name, rx in RULES if rx.search(norm)]
    return InjectionResult(bool(hits), hits)
