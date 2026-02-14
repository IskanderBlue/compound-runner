import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from compound_runner.observability.retention import append_history, prune_verbose_artifacts


def test_prune_verbose_artifacts_deletes_old_verbose_files(tmp_path: Path) -> None:
    logs_repo_root = tmp_path / "private-logs"
    old_run = logs_repo_root / "logs" / "compound" / "2025-12-01" / "run_old"
    new_run = logs_repo_root / "logs" / "compound" / "2026-02-10" / "run_new"
    old_run.mkdir(parents=True)
    new_run.mkdir(parents=True)

    (old_run / "commands.log").write_text("old", encoding="utf-8")
    (old_run / "gate-results.json").write_text("{}", encoding="utf-8")
    (new_run / "commands.log").write_text("new", encoding="utf-8")

    result = prune_verbose_artifacts(
        logs_repo_root=logs_repo_root,
        keep_days=30,
        now=datetime(2026, 2, 14, tzinfo=UTC),
    )
    assert result.deleted_files == 2
    assert (new_run / "commands.log").exists()
    assert not (old_run / "commands.log").exists()


def test_append_history_writes_jsonl_with_required_schema(tmp_path: Path) -> None:
    logs_repo_root = tmp_path / "private-logs"
    entry = {
        "run_id": "run_abc123",
        "task": "nightly task",
        "start_time": "2026-02-14T00:00:00Z",
        "end_time": "2026-02-14T00:05:00Z",
        "iterations": 7,
        "outcome": "gate_failed",
        "pr_url": None,
        "secrets_redacted": {"count": 0, "categories": []},
        "gate_results_summary": {"required_passed": False},
    }
    history_path = append_history(logs_repo_root=logs_repo_root, entry=entry)
    payload = history_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(payload) == 1
    assert json.loads(payload[0])["run_id"] == "run_abc123"


def test_append_history_rejects_unknown_keys(tmp_path: Path) -> None:
    logs_repo_root = tmp_path / "private-logs"
    entry = {
        "run_id": "run_abc123",
        "task": "nightly task",
        "start_time": "2026-02-14T00:00:00Z",
        "end_time": "2026-02-14T00:05:00Z",
        "iterations": 7,
        "outcome": "gate_failed",
        "pr_url": None,
        "secrets_redacted": {"count": 0, "categories": []},
        "gate_results_summary": {"required_passed": False},
        "raw_logs": "forbidden",
    }
    with pytest.raises(ValueError):
        append_history(logs_repo_root=logs_repo_root, entry=entry)
