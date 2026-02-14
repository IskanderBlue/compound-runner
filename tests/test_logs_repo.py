from datetime import UTC, datetime
from pathlib import Path

import pytest

from compound_runner.observability.logs_repo import create_run_context


def test_create_run_context_generates_run_id_and_paths(tmp_path: Path) -> None:
    repo_root = tmp_path / "public-repo"
    logs_repo_root = tmp_path / "private-logs"
    repo_root.mkdir()
    logs_repo_root.mkdir()

    now = datetime(2026, 2, 14, 12, 34, 56, tzinfo=UTC)
    context = create_run_context(repo_root=repo_root, logs_repo_root=logs_repo_root, now=now)

    assert context.run_id.startswith("run_20260214T123456Z_")
    assert context.artifact_dir == logs_repo_root / "logs" / "compound" / "2026-02-14" / context.run_id
    assert context.artifact_path("gate-results.json").name == "gate-results.json"
    assert context.artifact_dir.exists()


def test_create_run_context_uses_provided_run_id(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_repo_root = tmp_path / "logs-repo"
    repo_root.mkdir()
    logs_repo_root.mkdir()
    context = create_run_context(repo_root=repo_root, logs_repo_root=logs_repo_root, run_id="run_abc123")
    assert context.run_id == "run_abc123"


def test_create_run_context_rejects_public_repo_paths(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    with pytest.raises(ValueError):
        create_run_context(repo_root=repo_root, logs_repo_root=repo_root)

    nested_logs = repo_root / "logs"
    nested_logs.mkdir()
    with pytest.raises(ValueError):
        create_run_context(repo_root=repo_root, logs_repo_root=nested_logs)
