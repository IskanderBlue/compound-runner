import subprocess
from pathlib import Path

from compound_runner.orchestrator.runner import (
    NightlyOrchestrator,
    OrchestratorConfig,
    StepConfig,
)
from compound_runner.phases.policy import PhaseSettings


class _Completed:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _build_config(task_command: str, review_command: str) -> OrchestratorConfig:
    return OrchestratorConfig(
        task_step=StepConfig(name="task_step", command=task_command, timeout_seconds=10),
        review_step=StepConfig(name="review_step", command=review_command, timeout_seconds=10),
        cleanup_keep_days=30,
    )


def test_orchestrator_runs_task_then_review_and_records_states(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    orchestrator = NightlyOrchestrator(repo_root=repo_root)

    def _fake_run(command, **kwargs):
        if "task" in command:
            return _Completed(0, "task ok", "")
        return _Completed(0, "review ok", "")

    monkeypatch.setattr("compound_runner.orchestrator.runner.subprocess.run", _fake_run)
    result, context = orchestrator.run(
        config=_build_config("task", "review"),
        logs_repo_root=logs_root,
        run_id="run_test",
    )
    assert result.outcome == "pr_opened"
    assert result.state_transitions == [
        "run_started",
        "task_step_started",
        "task_step_completed",
        "review_step_started",
        "review_step_completed",
        "run_pr_opened",
    ]
    assert context.artifact_path("run-summary.json").exists()


def test_orchestrator_maps_task_gate_failure_outcome(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    orchestrator = NightlyOrchestrator(repo_root=repo_root)
    monkeypatch.setattr(
        "compound_runner.orchestrator.runner.subprocess.run",
        lambda command, **kwargs: _Completed(20, "", "gate failed"),
    )
    result, _context = orchestrator.run(
        config=_build_config("task", "review"),
        logs_repo_root=logs_root,
        run_id="run_gate_fail",
    )
    assert result.outcome == "gate_failed"
    assert "review_step_started" in result.state_transitions


def test_orchestrator_handles_task_timeout(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    orchestrator = NightlyOrchestrator(repo_root=repo_root)

    def _timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="task", timeout=10)

    monkeypatch.setattr("compound_runner.orchestrator.runner.subprocess.run", _timeout)
    result, _context = orchestrator.run(
        config=_build_config("task", "review"),
        logs_repo_root=logs_root,
        run_id="run_timeout",
    )
    assert result.outcome == "timeout"
    assert "review_step_started" not in result.state_transitions


def test_phase0_disables_execution_and_returns_dry_run(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    orchestrator = NightlyOrchestrator(repo_root=repo_root)
    called = {"count": 0}

    def _fake_run(*args, **kwargs):
        called["count"] += 1
        return _Completed(0)

    monkeypatch.setattr("compound_runner.orchestrator.runner.subprocess.run", _fake_run)
    result, _context = orchestrator.run(
        config=_build_config("task", "review"),
        logs_repo_root=logs_root,
        run_id="run_phase0",
        phase=PhaseSettings(phase="phase0", write_mode=False, pr_mode="disabled", enforcement="dry_run"),
    )
    assert result.outcome == "dry_run"
    assert called["count"] == 0
    assert "task_step_skipped_dry_run" in result.state_transitions
