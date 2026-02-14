"""Private logs-repo run context and artifact pathing."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RunContext:
    run_id: str
    logs_repo_root: Path
    run_date: str
    artifact_dir: Path

    def artifact_path(self, filename: str) -> Path:
        return self.artifact_dir / filename


def _is_relative_to(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def _validate_logs_repo_root(repo_root: Path, logs_repo_root: Path) -> None:
    if logs_repo_root == repo_root:
        raise ValueError("logs_repo_root must not be the public code repo root")
    if _is_relative_to(logs_repo_root, repo_root):
        raise ValueError("logs_repo_root must not be inside the public code repo")
    if _is_relative_to(repo_root, logs_repo_root):
        raise ValueError("public code repo must not be inside logs_repo_root")


def create_run_context(
    *,
    repo_root: Path,
    logs_repo_root: Path,
    run_id: str | None = None,
    now: datetime | None = None,
) -> RunContext:
    resolved_repo = repo_root.resolve()
    resolved_logs = logs_repo_root.resolve()
    _validate_logs_repo_root(repo_root=resolved_repo, logs_repo_root=resolved_logs)

    timestamp = now or datetime.now(UTC)
    run_date = timestamp.date().isoformat()
    resolved_run_id = run_id or f"run_{timestamp.strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    artifact_dir = resolved_logs / "logs" / "compound" / run_date / resolved_run_id
    artifact_dir.mkdir(parents=True, exist_ok=True)
    return RunContext(
        run_id=resolved_run_id,
        logs_repo_root=resolved_logs,
        run_date=run_date,
        artifact_dir=artifact_dir,
    )
