import json
from pathlib import Path

from compound_runner.quality_gates.runner import (
    DiffMetrics,
    ExecutionLimits,
    GateDefinition,
    QualityGatesRunner,
    load_config,
)


def test_required_gate_failure_prevents_pr(monkeypatch, tmp_path: Path) -> None:
    runner = QualityGatesRunner(repo_root=tmp_path)
    results = iter([(1, "", "lint failed", 12), (0, "ok", "", 7)])
    monkeypatch.setattr(runner, "_run_command", lambda _cmd: next(results))
    monkeypatch.setattr(
        runner,
        "_collect_diff_metrics",
        lambda: DiffMetrics(
            files_changed=2,
            loc_added=10,
            loc_removed=3,
            loc_delta=13,
            new_files=0,
            max_single_file_loc_change=8,
        ),
    )

    summary = runner.run(
        gates=[
            GateDefinition(name="lint", command="ruff check .", required=True),
            GateDefinition(name="advisory", command="bandit -r .", required=False),
        ],
        limits=ExecutionLimits(),
    )
    assert summary.all_required_gates_passed is False
    assert summary.pr_allowed is False


def test_limit_failure_prevents_pr(monkeypatch, tmp_path: Path) -> None:
    runner = QualityGatesRunner(repo_root=tmp_path)
    monkeypatch.setattr(runner, "_run_command", lambda _cmd: (0, "ok", "", 3))
    monkeypatch.setattr(
        runner,
        "_collect_diff_metrics",
        lambda: DiffMetrics(
            files_changed=31,
            loc_added=700,
            loc_removed=200,
            loc_delta=900,
            new_files=11,
            max_single_file_loc_change=350,
        ),
    )

    summary = runner.run(
        gates=[GateDefinition(name="tests", command="pytest", required=True)],
        limits=ExecutionLimits(
            max_files_changed=30,
            max_loc_delta=800,
            max_new_files=10,
            max_single_file_loc_change=300,
        ),
    )
    assert summary.all_required_gates_passed is True
    assert summary.all_limits_passed is False
    assert len(summary.limit_failures) == 4
    assert summary.pr_allowed is False


def test_config_drives_gates_and_summary_artifact(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "quality-gates.json"
    config_path.write_text(
        json.dumps(
            {
                "gates": [
                    {"name": "gate-a", "command": "cmd a", "required": True},
                    {"name": "gate-b", "command": "cmd b", "required": False},
                ],
                "limits": {"max_files_changed": 5},
            }
        ),
        encoding="utf-8",
    )
    gates, limits = load_config(config_path)
    assert [gate.name for gate in gates] == ["gate-a", "gate-b"]
    assert limits.max_files_changed == 5

    runner = QualityGatesRunner(repo_root=tmp_path)
    monkeypatch.setattr(runner, "_run_command", lambda _cmd: (0, "ok", "", 1))
    monkeypatch.setattr(
        runner,
        "_collect_diff_metrics",
        lambda: DiffMetrics(
            files_changed=1,
            loc_added=1,
            loc_removed=0,
            loc_delta=1,
            new_files=0,
            max_single_file_loc_change=1,
        ),
    )
    summary = runner.run(gates=gates, limits=limits)
    summary_path = tmp_path / "logs-repo" / "logs" / "compound" / "2026-02-14" / "gate-results.json"
    runner.write_summary(summary_path=summary_path, summary=summary)

    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert payload["pr_allowed"] is True
    assert len(payload["gate_results"]) == 2
