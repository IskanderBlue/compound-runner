"""Heuristic contradiction checker for instruction update proposals."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

TOKEN_PATTERN = re.compile(r"[a-z0-9_/-]+", re.IGNORECASE)

STRICT_TERMS = {"must", "never", "required", "require", "hard-block", "denylist", "forbid"}
WEAK_TERMS = {"may", "optional", "advisory", "best-effort", "if-possible", "can"}
NEGATION_TERMS = {"not", "never", "no", "forbid", "forbidden", "disallow", "blocked"}
ABSOLUTE_TERMS = {"always", "never"}
SCOPE_TERMS = {"unless", "except", "only", "when", "in", "mode"}
SAFETY_QUALITY_TERMS = {
    "safe-runner",
    "denylist",
    "hard-block",
    "quality",
    "gate",
    "gates",
    "test",
    "tests",
    "lint",
    "security",
    "pr",
    "merge",
    "main",
}
STOPWORDS = {
    "the",
    "a",
    "an",
    "to",
    "for",
    "of",
    "and",
    "or",
    "is",
    "are",
    "be",
    "this",
    "that",
    "it",
    "on",
    "by",
    "with",
    "as",
    "from",
    "at",
    "all",
    "any",
}


def _extract_candidate_rules(text: str) -> list[tuple[int, str]]:
    rules: list[tuple[int, str]] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#") or line.startswith("```"):
            continue
        if line.startswith(("-", "*")):
            line = line[1:].strip()
        elif re.match(r"^\d+\.\s+", line):
            line = re.sub(r"^\d+\.\s+", "", line)
        if len(line.split()) < 3:
            continue
        rules.append((line_no, line))
    return rules


def _tokenize(text: str) -> set[str]:
    return {
        token.lower()
        for token in TOKEN_PATTERN.findall(text.lower())
        if token.lower() not in STOPWORDS and len(token) > 1
    }


def _subject_overlap(a: set[str], b: set[str]) -> float:
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _contains_any(tokens: set[str], words: set[str]) -> bool:
    return any(token in words for token in tokens)


@dataclass(frozen=True, slots=True)
class RuleFinding:
    classification: str
    existing_rule_ref: str | None
    proposed_rule: str
    reason: str
    conflict_type: str | None
    suggested_merged_wording: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "classification": self.classification,
            "existing_rule_ref": self.existing_rule_ref,
            "proposed_rule": self.proposed_rule,
            "reason": self.reason,
            "conflict_type": self.conflict_type,
            "suggested_merged_wording": self.suggested_merged_wording,
        }


@dataclass(frozen=True, slots=True)
class ContradictionReport:
    findings: list[RuleFinding]

    def as_dict(self) -> dict[str, object]:
        return {"findings": [finding.as_dict() for finding in self.findings]}

    @property
    def has_conflicts(self) -> bool:
        return any(f.classification == "needs_human_review" for f in self.findings)


class ContradictionChecker:
    """Compare proposed instruction updates against existing instruction files."""

    def __init__(self, overlap_threshold: float = 0.2):
        self.overlap_threshold = overlap_threshold

    def _negation_conflict(
        self, existing_tokens: set[str], proposed_tokens: set[str]
    ) -> tuple[bool, str]:
        existing_neg = _contains_any(existing_tokens, NEGATION_TERMS)
        proposed_neg = _contains_any(proposed_tokens, NEGATION_TERMS)
        if existing_neg != proposed_neg:
            return True, "proposed rule appears to negate an existing directive on the same topic"
        return False, ""

    def _safety_weakening_conflict(
        self, existing_tokens: set[str], proposed_tokens: set[str]
    ) -> tuple[bool, str]:
        existing_is_safety = _contains_any(existing_tokens, SAFETY_QUALITY_TERMS)
        proposed_is_safety = _contains_any(proposed_tokens, SAFETY_QUALITY_TERMS)
        if not (existing_is_safety and proposed_is_safety):
            return False, ""
        existing_strict = _contains_any(existing_tokens, STRICT_TERMS)
        proposed_weak = _contains_any(proposed_tokens, WEAK_TERMS)
        if existing_strict and proposed_weak:
            return True, "proposed rule weakens an existing safety/quality requirement"
        return False, ""

    def _absolute_scope_conflict(
        self, existing_tokens: set[str], proposed_tokens: set[str]
    ) -> tuple[bool, str]:
        proposed_absolute = _contains_any(proposed_tokens, ABSOLUTE_TERMS)
        existing_scoped = _contains_any(existing_tokens, SCOPE_TERMS)
        if proposed_absolute and existing_scoped:
            return True, "proposed absolute rule conflicts with existing scoped guidance"
        return False, ""

    def _match_existing(
        self, proposed_tokens: set[str], existing_rules: list[tuple[int, str, set[str]]]
    ) -> tuple[int, str, set[str], float] | None:
        best: tuple[int, str, set[str], float] | None = None
        for line_no, text, tokens in existing_rules:
            overlap = _subject_overlap(proposed_tokens, tokens)
            if overlap < self.overlap_threshold:
                continue
            if best is None or overlap > best[3]:
                best = (line_no, text, tokens, overlap)
        return best

    def check(self, existing_texts: list[tuple[str, str]], proposed_text: str) -> ContradictionReport:
        indexed_existing: list[tuple[int, str, set[str]]] = []
        for source_name, text in existing_texts:
            for line_no, rule in _extract_candidate_rules(text):
                indexed_existing.append((line_no, f"{source_name}:{line_no} {rule}", _tokenize(rule)))

        findings: list[RuleFinding] = []
        for _line_no, proposed_rule in _extract_candidate_rules(proposed_text):
            proposed_tokens = _tokenize(proposed_rule)
            match = self._match_existing(proposed_tokens=proposed_tokens, existing_rules=indexed_existing)
            if match is None:
                findings.append(
                    RuleFinding(
                        classification="safe_to_apply",
                        existing_rule_ref=None,
                        proposed_rule=proposed_rule,
                        reason="no conflicting existing rule detected",
                        conflict_type=None,
                        suggested_merged_wording=None,
                    )
                )
                continue

            existing_line_no, existing_ref, existing_tokens, _ = match
            _ = existing_line_no
            conflict_checks = (
                ("negation", self._negation_conflict(existing_tokens, proposed_tokens)),
                ("safety_weakening", self._safety_weakening_conflict(existing_tokens, proposed_tokens)),
                ("absolute_scope", self._absolute_scope_conflict(existing_tokens, proposed_tokens)),
            )

            conflict_type = None
            conflict_reason = ""
            for kind, (is_conflict, reason) in conflict_checks:
                if is_conflict:
                    conflict_type = kind
                    conflict_reason = reason
                    break

            if conflict_type is None:
                findings.append(
                    RuleFinding(
                        classification="safe_to_apply",
                        existing_rule_ref=existing_ref,
                        proposed_rule=proposed_rule,
                        reason="topic overlaps with existing guidance but no contradiction heuristic matched",
                        conflict_type=None,
                        suggested_merged_wording=None,
                    )
                )
                continue

            findings.append(
                RuleFinding(
                    classification="needs_human_review",
                    existing_rule_ref=existing_ref,
                    proposed_rule=proposed_rule,
                    reason=conflict_reason,
                    conflict_type=conflict_type,
                    suggested_merged_wording=(
                        "Retain existing safety constraints and narrow scope explicitly; "
                        "avoid replacing strict directives with optional language."
                    ),
                )
            )

        return ContradictionReport(findings=findings)

    @staticmethod
    def write_report(report_path: Path, report: ContradictionReport) -> None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
