"""Secret redaction pipeline for persisted artifacts."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass


PATTERN_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("github_pat", re.compile(r"github_pat_[A-Za-z0-9_]{10,}")),
    ("github_token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{12,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")),
    ("dsn_password", re.compile(r"://[^/\s:@]+:[^@\s]+@")),
]

KEY_NAME_RULE = re.compile(
    r"(?i)\b(api_key|token|secret|password|authorization|cookie)\b\s*[:=]\s*([^\s,;]+)"
)
AUTH_HEADER_RULE = re.compile(r"(?i)(authorization:\s*)([^\r\n]+)")
ENV_DUMP_LINE_RULE = re.compile(r"(?i)^\s*(env|set|printenv)\s*$")
TOKEN_CANDIDATE_RULE = re.compile(r"[A-Za-z0-9_\-+/=]{20,}")


@dataclass(frozen=True, slots=True)
class RedactionSummary:
    count: int
    categories: list[str]


def _shannon_entropy(value: str) -> float:
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    entropy = 0.0
    length = len(value)
    for count in counts.values():
        p = count / length
        entropy -= p * math.log2(p)
    return entropy


def redact_text(text: str) -> tuple[str, RedactionSummary]:
    redacted = text
    categories: list[str] = []
    count = 0

    for category, pattern in PATTERN_RULES:
        while True:
            match = pattern.search(redacted)
            if not match:
                break
            categories.append(category)
            count += 1
            redacted = redacted[: match.start()] + f"[REDACTED:{category}]" + redacted[match.end() :]

    # Key-name detector
    def _key_repl(match: re.Match[str]) -> str:
        nonlocal count
        categories.append("key_name")
        count += 1
        return f"{match.group(1)}=[REDACTED:key_name]"

    redacted = KEY_NAME_RULE.sub(_key_repl, redacted)

    # Auth header scrubber
    def _auth_repl(match: re.Match[str]) -> str:
        nonlocal count
        categories.append("auth_header")
        count += 1
        return f"{match.group(1)}[REDACTED:auth_header]"

    redacted = AUTH_HEADER_RULE.sub(_auth_repl, redacted)

    # Env dump scrubber (command-like lines)
    for line in redacted.splitlines():
        if ENV_DUMP_LINE_RULE.match(line):
            categories.append("env_dump")
            count += 1
            redacted = redacted.replace(line, "[REDACTED:env_dump_command]")

    # Entropy detector after known-pattern masking
    for candidate in TOKEN_CANDIDATE_RULE.findall(redacted):
        if candidate.startswith("[REDACTED:"):
            continue
        if _shannon_entropy(candidate) >= 4.0:
            categories.append("high_entropy")
            count += 1
            redacted = redacted.replace(candidate, "[REDACTED:high_entropy]")

    unique_categories = sorted(set(categories))
    return redacted, RedactionSummary(count=count, categories=unique_categories)


def redact_payload(payload: object) -> tuple[object, RedactionSummary]:
    categories: list[str] = []
    count = 0

    def _merge(summary: RedactionSummary) -> None:
        nonlocal count
        count += summary.count
        categories.extend(summary.categories)

    def _walk(value: object) -> object:
        if isinstance(value, str):
            redacted, summary = redact_text(value)
            _merge(summary)
            return redacted
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, tuple):
            return [_walk(item) for item in value]
        if isinstance(value, dict):
            return {str(k): _walk(v) for k, v in value.items()}
        return value

    output = _walk(payload)
    return output, RedactionSummary(count=count, categories=sorted(set(categories)))
