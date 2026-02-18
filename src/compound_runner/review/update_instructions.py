"""Stage all instruction proposals into AGENTS.md/CLAUDE.md for PR review."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .extract import InstructionProposal

SECTION_HEADER = "## Automation Learnings"
SECTION_MARKER_START = "<!-- automation-learnings-start -->"
SECTION_MARKER_END = "<!-- automation-learnings-end -->"

MAX_RULES_PER_UPDATE = 10


@dataclass(frozen=True, slots=True)
class ClassifiedProposal:
    proposal: InstructionProposal
    classification: str  # "safe_to_apply" or "needs_human_review"


@dataclass(frozen=True, slots=True)
class UpdateResult:
    target_file: str
    rules_written: int
    rules_skipped: int
    file_path: Path


def _find_or_create_section(content: str) -> tuple[str, int, int]:
    """Find the automation learnings section or create it at end of file.

    Returns (content_with_markers, insert_start, insert_end) where
    insert_start..insert_end is the range to replace with new section content.
    """
    start_idx = content.find(SECTION_MARKER_START)
    end_idx = content.find(SECTION_MARKER_END)

    if start_idx >= 0 and end_idx >= 0:
        return content, start_idx, end_idx + len(SECTION_MARKER_END)

    if not content.endswith("\n"):
        content += "\n"
    insert_pos = len(content)
    return content, insert_pos, insert_pos


def _build_section(classified: list[ClassifiedProposal], run_id: str) -> str:
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [
        SECTION_MARKER_START,
        SECTION_HEADER,
        "",
    ]
    for item in classified:
        marker = "✅" if item.classification == "safe_to_apply" else "⚠️ needs review"
        lines.append(f"- {item.proposal.proposed_rule}  ")
        lines.append(
            f"  _Source: `{item.proposal.source_run_id}` ({timestamp}) — {marker}_"
        )
    lines.append("")
    lines.append(SECTION_MARKER_END)
    return "\n".join(lines) + "\n"


def stage_proposals(
    repo_root: Path,
    classified: list[ClassifiedProposal],
    run_id: str,
) -> list[UpdateResult]:
    """Write all proposals into instruction files for PR review.

    Groups proposals by target_file, caps at MAX_RULES_PER_UPDATE per file,
    and writes into a delimited section.  Each rule is annotated with its
    contradiction-checker classification so the human reviewer can see which
    are considered safe and which need attention.
    """
    grouped: dict[str, list[ClassifiedProposal]] = {}
    for item in classified:
        grouped.setdefault(item.proposal.target_file, []).append(item)

    results: list[UpdateResult] = []
    for target_file, file_items in grouped.items():
        to_write = file_items[:MAX_RULES_PER_UPDATE]
        skipped = len(file_items) - len(to_write)

        file_path = repo_root / target_file
        if file_path.exists():
            content = file_path.read_text(encoding="utf-8")
        else:
            content = f"# {target_file.replace('.md', '')}\n\n"

        content, start, end = _find_or_create_section(content)
        section = _build_section(to_write, run_id)
        new_content = content[:start] + section + content[end:]
        file_path.write_text(new_content, encoding="utf-8")

        results.append(UpdateResult(
            target_file=target_file,
            rules_written=len(to_write),
            rules_skipped=skipped,
            file_path=file_path,
        ))

    return results
