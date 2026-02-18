"""Scan private logs repo for recent run artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path


SCAN_CURSOR_FILENAME = ".last-scan.json"


@dataclass(frozen=True, slots=True)
class RunArtifacts:
    run_id: str
    run_date: str
    outcome: str
    task: str
    summary_path: Path
    transcript_path: Path | None
    commands_log_path: Path | None
    explicit_learnings_path: Path | None


@dataclass(frozen=True, slots=True)
class ScanCursor:
    last_scan: datetime
    last_run_id: str


def _cursor_path(logs_repo_root: Path) -> Path:
    return logs_repo_root / SCAN_CURSOR_FILENAME


def load_scan_cursor(logs_repo_root: Path, repo_key: str) -> ScanCursor | None:
    """Load the last-scan cursor for a given repo."""
    path = _cursor_path(logs_repo_root)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    repos = data.get("repos", {})
    entry = repos.get(repo_key)
    if not isinstance(entry, dict):
        return None
    try:
        last_scan = datetime.fromisoformat(entry["last_scan"])
    except (KeyError, ValueError, TypeError):
        return None
    return ScanCursor(
        last_scan=last_scan,
        last_run_id=entry.get("last_run_id", ""),
    )


def save_scan_cursor(
    logs_repo_root: Path,
    repo_key: str,
    cursor: ScanCursor,
) -> None:
    """Persist the last-scan cursor for a given repo."""
    path = _cursor_path(logs_repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)

    data: dict[str, object] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}

    repos = data.get("repos")
    if not isinstance(repos, dict):
        repos = {}
    repos[repo_key] = {
        "last_scan": cursor.last_scan.isoformat(),
        "last_run_id": cursor.last_run_id,
    }
    data["repos"] = repos
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def scan_recent_runs(
    logs_repo_root: Path,
    *,
    since: datetime | None = None,
    since_hours: int = 24,
    now: datetime | None = None,
    include_outcomes: set[str] | None = None,
) -> list[RunArtifacts]:
    """Find runs updated since a cutoff time in the logs repo.

    Priority for cutoff: ``since`` parameter > ``since_hours`` fallback.
    Scans YYYY-MM-DD/<run_id>/run-summary.json files.
    Returns runs sorted newest-first.
    """
    timestamp = now or datetime.now(UTC)
    cutoff = since if since is not None else (timestamp - timedelta(hours=since_hours))
    base_dir = logs_repo_root
    if not base_dir.exists():
        return []

    allowed_outcomes = include_outcomes or {"pr_opened", "dry_run"}
    runs: list[RunArtifacts] = []

    for date_dir in sorted(base_dir.iterdir(), reverse=True):
        if not date_dir.is_dir():
            continue
        try:
            dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        if dir_date.date() < (cutoff - timedelta(days=1)).date():
            continue

        for run_dir in sorted(date_dir.iterdir(), reverse=True):
            if not run_dir.is_dir():
                continue
            summary_path = run_dir / "run-summary.json"
            if not summary_path.exists():
                continue
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue

            start_time_str = summary.get("start_time", "")
            try:
                start_time = datetime.fromisoformat(start_time_str)
            except (ValueError, TypeError):
                continue
            if start_time < cutoff:
                continue

            outcome = summary.get("outcome", "")
            if outcome not in allowed_outcomes:
                continue

            transcript_path = run_dir / "agent-transcript.jsonl"
            commands_log_path = run_dir / "commands.log"
            explicit_learnings_path = run_dir / "explicit-learnings.jsonl"

            runs.append(RunArtifacts(
                run_id=summary.get("run_id", run_dir.name),
                run_date=date_dir.name,
                outcome=outcome,
                task=summary.get("task", ""),
                summary_path=summary_path,
                transcript_path=transcript_path if transcript_path.exists() else None,
                commands_log_path=commands_log_path if commands_log_path.exists() else None,
                explicit_learnings_path=(
                    explicit_learnings_path if explicit_learnings_path.exists() else None
                ),
            ))

    return runs
