import json
from pathlib import Path

from compound_runner.pr_metadata.bridge import GateSummary, PRMetadataBridge, RunMetadata


def test_gate_summary_from_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "gate-results.json"
    artifact.write_text(
        json.dumps(
            {
                "all_required_gates_passed": False,
                "all_limits_passed": True,
                "pr_allowed": False,
                "limit_failures": [],
                "gate_results": [
                    {"name": "ruff", "required": True, "passed": False},
                    {"name": "pytest", "required": True, "passed": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    summary = GateSummary.from_gate_results_json(artifact)
    assert summary.required_passed is False
    assert summary.failed_required_gates == ["ruff"]


def test_rendered_pr_body_is_minimal_and_contains_run_metadata() -> None:
    metadata = RunMetadata(
        run_id="run_20260214T050000Z_ab12cd34",
        commit_shas=["abc123def4567890", "1111222233334444"],
        gate_summary=GateSummary(
            required_passed=True,
            limits_passed=True,
            pr_allowed=True,
            failed_required_gates=[],
            limit_failures=[],
        ),
    )
    body = PRMetadataBridge.render_body(metadata, repo_url="https://github.com/org/repo")
    assert "run_20260214T050000Z_ab12cd34" in body
    assert "/commit/abc123def4567890" in body
    assert "intentionally excludes raw logs, transcripts, and artifacts" in body
