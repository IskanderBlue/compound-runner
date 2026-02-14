"""Safe-runner execution pipeline with policy enforcement and structured logging."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from compound_runner.observability.redaction import redact_payload

from .policy import Classification, classify_command
from .task_contract import (
    TaskContractError,
    get_allowed_commands_block_body,
    load_allowed_command_templates,
)

READ_ONLY_PROGRAMS = {"cat", "type", "Get-Content", "rg", "grep", "Select-String"}


@dataclass(frozen=True, slots=True)
class RunResult:
    """Result record for one command run attempt."""

    command: str
    exit_code: int
    outcome: str
    reason_code: str
    stdout: str
    stderr: str


class SafeRunner:
    """Policy-enforcing command runner for unattended execution."""

    def __init__(self, task_md_path: Path | None = None, commands_log_path: Path | None = None):
        self.task_md_path = task_md_path.resolve() if task_md_path else None
        self.commands_log_path = commands_log_path
        self.allowed_templates: set[tuple[str, ...]] = set()
        self._initial_allowed_block_body: str | None = None
        if self.task_md_path:
            markdown = self.task_md_path.read_text(encoding="utf-8")
            self.allowed_templates = set(load_allowed_command_templates(self.task_md_path))
            self._initial_allowed_block_body = get_allowed_commands_block_body(markdown)

    def _log_event(self, payload: dict[str, object]) -> None:
        if not self.commands_log_path:
            return
        redacted_payload, _summary = redact_payload(payload)
        self.commands_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.commands_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(redacted_payload, ensure_ascii=True))
            f.write("\n")

    def _templates_unchanged(self) -> bool:
        if not self.task_md_path or self._initial_allowed_block_body is None:
            return True
        markdown = self.task_md_path.read_text(encoding="utf-8")
        current = get_allowed_commands_block_body(markdown)
        return current == self._initial_allowed_block_body

    def _tokenize(self, command: str) -> tuple[str, ...] | None:
        try:
            return tuple(shlex.split(command))
        except ValueError:
            return None

    def _attempts_to_modify_task_contract(self, command: str, argv: tuple[str, ...] | None) -> bool:
        if not self.task_md_path or argv is None:
            return False
        program = argv[0]
        if program in READ_ONLY_PROGRAMS:
            return False
        command_lower = command.lower()
        task_posix = self.task_md_path.as_posix().lower()
        task_native = str(self.task_md_path).lower()
        return task_posix in command_lower or task_native in command_lower

    def _is_soft_block_approved(self, argv: tuple[str, ...] | None) -> bool:
        if argv is None:
            return False
        return argv in self.allowed_templates

    def run(self, command: str) -> RunResult:
        timestamp = datetime.now(UTC).isoformat()
        decision = classify_command(command)
        argv = self._tokenize(command)

        if self._attempts_to_modify_task_contract(command, argv):
            result = RunResult(
                command=command,
                exit_code=2,
                outcome="policy_blocked",
                reason_code="HARD_TASK_CONTRACT_SELF_MODIFICATION",
                stdout="",
                stderr="Task contract mutation attempts are forbidden during run.",
            )
            self._log_event(
                {
                    "ts": timestamp,
                    "command": command,
                    "classification": Classification.HARD_BLOCK.value,
                    "reason_code": result.reason_code,
                    "exit_code": result.exit_code,
                    "outcome": result.outcome,
                }
            )
            return result

        if decision.classification == Classification.HARD_BLOCK:
            result = RunResult(
                command=command,
                exit_code=2,
                outcome="policy_blocked",
                reason_code=decision.reason_code,
                stdout="",
                stderr=decision.details or "Blocked by hard denylist policy.",
            )
            self._log_event(
                {
                    "ts": timestamp,
                    "command": command,
                    "classification": decision.classification.value,
                    "reason_code": result.reason_code,
                    "exit_code": result.exit_code,
                    "outcome": result.outcome,
                }
            )
            return result

        if decision.classification == Classification.SOFT_BLOCK:
            if not self._templates_unchanged():
                result = RunResult(
                    command=command,
                    exit_code=2,
                    outcome="policy_blocked",
                    reason_code="HARD_ALLOWED_COMMANDS_MODIFIED_DURING_RUN",
                    stdout="",
                    stderr="allowed_commands block changed during run.",
                )
                self._log_event(
                    {
                        "ts": timestamp,
                        "command": command,
                        "classification": Classification.HARD_BLOCK.value,
                        "reason_code": result.reason_code,
                        "exit_code": result.exit_code,
                        "outcome": result.outcome,
                    }
                )
                return result
            if not self._is_soft_block_approved(argv):
                result = RunResult(
                    command=command,
                    exit_code=2,
                    outcome="policy_blocked",
                    reason_code="SOFT_BLOCK_NOT_PREAPPROVED",
                    stdout="",
                    stderr="Soft-block command not explicitly preapproved in task allowed_commands.",
                )
                self._log_event(
                    {
                        "ts": timestamp,
                        "command": command,
                        "classification": decision.classification.value,
                        "reason_code": result.reason_code,
                        "exit_code": result.exit_code,
                        "outcome": result.outcome,
                    }
                )
                return result

        child_env = dict(os.environ)
        child_env["SAFE_RUNNER_CONTEXT"] = "1"
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            env=child_env,
        )
        result = RunResult(
            command=command,
            exit_code=completed.returncode,
            outcome="executed",
            reason_code=decision.reason_code,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )
        self._log_event(
            {
                "ts": timestamp,
                "command": command,
                "classification": decision.classification.value,
                "reason_code": result.reason_code,
                "exit_code": result.exit_code,
                "outcome": result.outcome,
            }
        )
        return result

    def run_or_raise(self, command: str) -> RunResult:
        """Run one command and raise on contract/parser failure."""

        try:
            return self.run(command)
        except TaskContractError:
            raise
