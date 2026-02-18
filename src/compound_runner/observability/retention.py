"""Retention and cleanup for private logs repo artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

VERBOSE_ARTIFACT_NAMES = {
    "commands.log",
    "agent-transcript.jsonl",
    "explicit-learnings.jsonl",
    "gate-results.json",
    "diff.patch",
    "contradiction-report.json",
    "review-summary.json",
    "run-summary.json",
}

HISTORY_KEYS = {
    "run_id",
    "task",
    "start_time",
    "end_time",
    "iterations",
    "outcome",
    "pr_url",
    "secrets_redacted",
    "gate_results_summary",
}


@dataclass(frozen=True, slots=True)
class CleanupResult:
    deleted_files: int
    deleted_dirs: int
    cutoff_date: str


def _parse_date_dir(name: str) -> datetime | None:
    try:
        parsed = datetime.strptime(name, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return None
    return parsed


def prune_verbose_artifacts(logs_repo_root: Path, *, keep_days: int = 30, now: datetime | None = None) -> CleanupResult:
    today = now or datetime.now(UTC)
    cutoff = today - timedelta(days=keep_days)
    base_dir = logs_repo_root
    if not base_dir.exists():
        return CleanupResult(deleted_files=0, deleted_dirs=0, cutoff_date=cutoff.date().isoformat())

    deleted_files = 0
    deleted_dirs = 0
    for date_dir in base_dir.iterdir():
        if not date_dir.is_dir():
            continue
        parsed = _parse_date_dir(date_dir.name)
        if parsed is None or parsed.date() >= cutoff.date():
            continue

        for path in date_dir.rglob("*"):
            if not path.is_file():
                continue
            if path.name in VERBOSE_ARTIFACT_NAMES:
                path.unlink()
                deleted_files += 1

        for run_dir in sorted(date_dir.glob("*"), reverse=True):
            if run_dir.is_dir() and not any(run_dir.iterdir()):
                run_dir.rmdir()
                deleted_dirs += 1
        if date_dir.is_dir() and not any(date_dir.iterdir()):
            date_dir.rmdir()
            deleted_dirs += 1

    return CleanupResult(
        deleted_files=deleted_files,
        deleted_dirs=deleted_dirs,
        cutoff_date=cutoff.date().isoformat(),
    )


def append_history(logs_repo_root: Path, entry: dict[str, object]) -> Path:
    unknown = set(entry.keys()) - HISTORY_KEYS
    if unknown:
        raise ValueError(f"history entry contains unsupported keys: {sorted(unknown)}")
    missing = HISTORY_KEYS - set(entry.keys())
    if missing:
        raise ValueError(f"history entry missing required keys: {sorted(missing)}")

    history_path = logs_repo_root / "history.jsonl"
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=True))
        f.write("\n")
    return history_path
