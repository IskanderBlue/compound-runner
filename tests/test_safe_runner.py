from pathlib import Path

from compound_runner.safe_runner.runner import SafeRunner


class _Completed:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _write_task(path: Path, lines: list[str]) -> None:
    path.write_text(
        "## Task\n\n```allowed_commands\n" + "\n".join(lines) + "\n```\n",
        encoding="utf-8",
    )


def test_hard_block_terminates_without_execution(monkeypatch, tmp_path: Path) -> None:
    called = {"value": False}

    def _fake_run(*args, **kwargs):
        called["value"] = True
        return _Completed()

    monkeypatch.setattr("compound_runner.safe_runner.runner.subprocess.run", _fake_run)
    runner = SafeRunner(commands_log_path=tmp_path / "commands.log")
    result = runner.run("gh pr merge 123")

    assert result.exit_code != 0
    assert result.reason_code == "HARD_GH_PR_MERGE"
    assert called["value"] is False


def test_soft_block_requires_preapproval(monkeypatch, tmp_path: Path) -> None:
    called = {"value": False}
    task_md = tmp_path / "task.md"
    _write_task(task_md, ["python manage.py makemigrations billing"])

    def _fake_run(*args, **kwargs):
        called["value"] = True
        return _Completed()

    monkeypatch.setattr("compound_runner.safe_runner.runner.subprocess.run", _fake_run)
    runner = SafeRunner(task_md_path=task_md)
    result = runner.run("pip install requests==2.32.3")

    assert result.exit_code != 0
    assert result.reason_code == "SOFT_BLOCK_NOT_PREAPPROVED"
    assert called["value"] is False


def test_soft_block_runs_when_explicitly_preapproved(monkeypatch, tmp_path: Path) -> None:
    task_md = tmp_path / "task.md"
    _write_task(task_md, ["pip install requests==2.32.3"])

    def _fake_run(*args, **kwargs):
        return _Completed(returncode=0, stdout="ok")

    monkeypatch.setattr("compound_runner.safe_runner.runner.subprocess.run", _fake_run)
    runner = SafeRunner(task_md_path=task_md)
    result = runner.run("pip install requests==2.32.3")

    assert result.exit_code == 0
    assert result.outcome == "executed"


def test_rejects_allowed_commands_mutation_during_run(monkeypatch, tmp_path: Path) -> None:
    task_md = tmp_path / "task.md"
    _write_task(task_md, ["pip install requests==2.32.3"])

    def _fake_run(*args, **kwargs):
        return _Completed(returncode=0)

    monkeypatch.setattr("compound_runner.safe_runner.runner.subprocess.run", _fake_run)
    runner = SafeRunner(task_md_path=task_md)

    _write_task(task_md, ["pip install urllib3==2.3.0"])
    result = runner.run("pip install requests==2.32.3")

    assert result.exit_code != 0
    assert result.reason_code == "HARD_ALLOWED_COMMANDS_MODIFIED_DURING_RUN"
