from pathlib import Path

from compound_runner.observability.redaction import redact_text
from compound_runner.orchestrator.runner import NightlyOrchestrator, OrchestratorConfig, StepConfig


def test_redact_text_masks_known_patterns_and_key_names() -> None:
    text = "token=ghp_12345678901234567890\nAuthorization: Bearer abcdef1234567890\nsk-abcDEF1234567890"
    redacted, summary = redact_text(text)
    assert "ghp_" not in redacted
    assert "sk-abc" not in redacted
    assert "Bearer abcdef1234567890" not in redacted
    assert summary.count >= 3


def test_redact_text_masks_env_dump_and_entropy_token() -> None:
    text = "env\nZXhhbXBsZVNlY3JldFRva2VuMTIzNDU2Nzg5MDE="
    redacted, summary = redact_text(text)
    assert "[REDACTED:env_dump_command]" in redacted
    assert "ZXhhbXBsZVNlY3JldFRva2Vu" not in redacted
    assert summary.count >= 2


def test_run_summary_includes_secrets_redacted_field(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()

    orchestrator = NightlyOrchestrator(repo_root=repo_root)
    config = OrchestratorConfig(
        task_step=StepConfig(name="task_step", command="echo token=ghp_12345678901234567890", timeout_seconds=5),
        review_step=StepConfig(name="review_step", command="echo done", timeout_seconds=5),
        cleanup_keep_days=30,
    )

    class _Completed:
        def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    monkeypatch.setattr(
        "compound_runner.orchestrator.runner.subprocess.run",
        lambda command, **kwargs: _Completed(0, "ok", ""),
    )
    _result, context = orchestrator.run(config=config, logs_repo_root=logs_root, run_id="run_redaction")
    payload = context.artifact_path("run-summary.json").read_text(encoding="utf-8")
    assert '"secrets_redacted"' in payload
