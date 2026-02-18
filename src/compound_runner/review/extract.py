"""Extract candidate instruction learnings from run artifacts."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .learnings_writer import read_explicit_learnings
from .logs_scan import RunArtifacts

LEARNING_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)\b(?:lesson|learning|takeaway|rule|guideline|convention)\s*:", re.MULTILINE),
    re.compile(r"(?i)\bshould\s+(?:always|never|avoid|prefer|ensure)\b"),
    re.compile(r"(?i)\b(?:AGENTS\.md|CLAUDE\.md)\b.*\b(?:add|update|append|include)\b"),
    re.compile(r"(?i)\b(?:add|update|append)\b.*\b(?:AGENTS\.md|CLAUDE\.md)\b"),
    re.compile(r"(?i)\bnote for future(?:\s+runs?)?\b"),
]

NOISE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^\s*\d+:\s"),
    re.compile(r"^\s*[\-=]{3,}\s*$"),
    re.compile(r"^\s*\$\s"),
    re.compile(r"^\s*>>>"),
]

MAX_PROPOSALS_PER_RUN = 10
MAX_CONTEXT_CHARS = 500


@dataclass(frozen=True, slots=True)
class Learning:
    evidence_ref: str
    text: str


@dataclass(frozen=True, slots=True)
class InstructionProposal:
    target_file: str
    proposed_rule: str
    evidence_refs: list[str]
    source_run_id: str


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    learnings: list[Learning]
    proposals: list[InstructionProposal]
    runs_scanned: list[str]


def _is_noise(line: str) -> bool:
    return any(pattern.match(line) for pattern in NOISE_PATTERNS)


def _extract_context(lines: list[str], match_idx: int, window: int = 3) -> str:
    start = max(0, match_idx - window)
    end = min(len(lines), match_idx + window + 1)
    context_lines = [line for line in lines[start:end] if not _is_noise(line)]
    return "\n".join(context_lines)[:MAX_CONTEXT_CHARS]


def _determine_target_file(text: str) -> str:
    if "claude.md" in text.lower():
        return "CLAUDE.md"
    return "AGENTS.md"


def _dedupe_proposals(proposals: list[InstructionProposal]) -> list[InstructionProposal]:
    seen: set[str] = set()
    result: list[InstructionProposal] = []
    for proposal in proposals:
        key = proposal.proposed_rule.strip().lower()
        if key not in seen:
            seen.add(key)
            result.append(proposal)
    return result


def extract_from_transcript(run: RunArtifacts) -> tuple[list[Learning], list[InstructionProposal]]:
    """Heuristic extraction from agent-transcript.jsonl."""
    if run.transcript_path is None:
        return [], []

    try:
        raw_text = run.transcript_path.read_text(encoding="utf-8")
    except OSError:
        return [], []

    text_chunks: list[str] = []
    for line in raw_text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            text_chunks.append(line)
            continue
        for key in ("content", "text", "message", "response"):
            val = obj.get(key)
            if isinstance(val, str):
                text_chunks.append(val)
                break

    all_lines = "\n".join(text_chunks).splitlines()
    learnings: list[Learning] = []
    proposals: list[InstructionProposal] = []

    for idx, line in enumerate(all_lines):
        if _is_noise(line):
            continue
        for pattern in LEARNING_PATTERNS:
            if pattern.search(line):
                context = _extract_context(all_lines, idx)
                evidence_ref = f"{run.run_id}:transcript:L{idx + 1}"
                learnings.append(Learning(evidence_ref=evidence_ref, text=context))
                target = _determine_target_file(context)
                proposed = line.strip()
                if proposed.startswith(("-", "*")):
                    proposed = proposed[1:].strip()
                if len(proposed) > 10:
                    proposals.append(InstructionProposal(
                        target_file=target,
                        proposed_rule=proposed,
                        evidence_refs=[evidence_ref],
                        source_run_id=run.run_id,
                    ))
                break

    return learnings, proposals[:MAX_PROPOSALS_PER_RUN]


def extract_from_commands_log(run: RunArtifacts) -> list[Learning]:
    """Extract learnings from blocked-command patterns in commands.log."""
    if run.commands_log_path is None:
        return []

    try:
        raw = run.commands_log_path.read_text(encoding="utf-8")
    except OSError:
        return []

    learnings: list[Learning] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        outcome = entry.get("outcome", "")
        if outcome in ("policy_blocked", "delegate_reject"):
            reason = entry.get("reason_code", "unknown")
            command = entry.get("command", "")
            learnings.append(Learning(
                evidence_ref=f"{run.run_id}:commands_log:{reason}",
                text=f"Command blocked ({reason}): {command[:200]}",
            ))

    return learnings


def extract_from_explicit_learnings(
    run: RunArtifacts,
) -> tuple[list[Learning], list[InstructionProposal]]:
    """Extract proposals from explicit-learnings.jsonl written by agents during the run."""
    if run.explicit_learnings_path is None:
        return [], []

    explicit = read_explicit_learnings(run.explicit_learnings_path.parent)
    learnings: list[Learning] = []
    proposals: list[InstructionProposal] = []

    for entry in explicit:
        evidence_ref = f"{run.run_id}:explicit:{entry.timestamp}"
        learnings.append(Learning(evidence_ref=evidence_ref, text=entry.text))
        if len(entry.text.strip()) > 10:
            proposals.append(InstructionProposal(
                target_file=entry.target_file,
                proposed_rule=entry.text.strip(),
                evidence_refs=[evidence_ref],
                source_run_id=run.run_id,
            ))

    return learnings, proposals


def heuristic_extract(runs: list[RunArtifacts]) -> ExtractionResult:
    """Run heuristic extraction across all provided run artifacts."""
    all_learnings: list[Learning] = []
    all_proposals: list[InstructionProposal] = []
    run_ids: list[str] = []

    for run in runs:
        run_ids.append(run.run_id)
        # Explicit learnings take priority (agent wrote them intentionally).
        explicit_learnings, explicit_proposals = extract_from_explicit_learnings(run)
        all_learnings.extend(explicit_learnings)
        all_proposals.extend(explicit_proposals)
        # Heuristic extraction from transcripts and command logs.
        transcript_learnings, transcript_proposals = extract_from_transcript(run)
        commands_learnings = extract_from_commands_log(run)
        all_learnings.extend(transcript_learnings)
        all_learnings.extend(commands_learnings)
        all_proposals.extend(transcript_proposals)

    return ExtractionResult(
        learnings=all_learnings,
        proposals=_dedupe_proposals(all_proposals),
        runs_scanned=run_ids,
    )


def external_extract(runs: list[RunArtifacts], extractor_cmd: str) -> ExtractionResult:
    """Run an external command to extract learnings.

    The command receives a JSON array of run summaries on stdin
    and must return JSON matching ExtractionResult schema on stdout.
    """
    input_data = []
    for run in runs:
        entry: dict[str, object] = {
            "run_id": run.run_id,
            "run_date": run.run_date,
            "outcome": run.outcome,
            "task": run.task,
        }
        if run.transcript_path:
            try:
                entry["transcript"] = run.transcript_path.read_text(encoding="utf-8")
            except OSError:
                pass
        input_data.append(entry)

    result = subprocess.run(
        extractor_cmd,
        shell=True,
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"External extractor failed (exit {result.returncode}): {result.stderr[:500]}"
        )

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"External extractor returned invalid JSON: {exc}") from exc

    learnings = [
        Learning(evidence_ref=item.get("evidence_ref", ""), text=item.get("text", ""))
        for item in payload.get("learnings", [])
    ]
    proposals = [
        InstructionProposal(
            target_file=item.get("target_file", "AGENTS.md"),
            proposed_rule=item.get("proposed_rule", ""),
            evidence_refs=item.get("evidence_refs", []),
            source_run_id=item.get("source_run_id", ""),
        )
        for item in payload.get("proposals", [])
    ]
    return ExtractionResult(
        learnings=learnings,
        proposals=_dedupe_proposals(proposals),
        runs_scanned=[run.run_id for run in runs],
    )
