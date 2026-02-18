"""Sequential nightly orchestration: task step then review step."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from compound_runner.observability.logs_repo import RunContext, create_run_context
from compound_runner.observability.redaction import redact_payload
from compound_runner.observability.retention import prune_verbose_artifacts
from compound_runner.phases.policy import PhaseSettings


EXIT_CODE_OUTCOME_MAP = {
    20: "gate_failed",
    21: "limit_exceeded",
    22: "policy_blocked",
}


@dataclass(frozen=True, slots=True)
class StepConfig:
    name: str
    command: str
    timeout_seconds: int


@dataclass(frozen=True, slots=True)
class OrchestratorConfig:
    task_step: StepConfig
    review_step: StepConfig
    cleanup_keep_days: int


@dataclass(frozen=True, slots=True)
class StepResult:
    name: str
    command: str
    exit_code: int
    duration_ms: int
    timed_out: bool
    stdout: str
    stderr: str
    state: str


@dataclass(frozen=True, slots=True)
class NightlyRunResult:
    run_id: str
    start_time: str
    end_time: str
    outcome: str
    state_transitions: list[str]
    task_step: StepResult
    review_step: StepResult | None
    phase: str | None
    write_mode: bool | None
    pr_mode: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "outcome": self.outcome,
            "state_transitions": self.state_transitions,
            "task_step": {
                "name": self.task_step.name,
                "command": self.task_step.command,
                "exit_code": self.task_step.exit_code,
                "duration_ms": self.task_step.duration_ms,
                "timed_out": self.task_step.timed_out,
                "state": self.task_step.state,
            },
            "review_step": None
            if self.review_step is None
            else {
                "name": self.review_step.name,
                "command": self.review_step.command,
                "exit_code": self.review_step.exit_code,
                "duration_ms": self.review_step.duration_ms,
                "timed_out": self.review_step.timed_out,
                "state": self.review_step.state,
            },
            "phase": self.phase,
            "write_mode": self.write_mode,
            "pr_mode": self.pr_mode,
        }


def load_config(path: Path) -> OrchestratorConfig:
    payload = json.loads(path.read_text(encoding="utf-8"))
    task = payload.get("task_step")
    review = payload.get("review_step")
    if not isinstance(task, dict) or not isinstance(review, dict):
        raise ValueError("config requires task_step and review_step objects")

    def _parse_step(data: dict[str, object], name: str) -> StepConfig:
        command = data.get("command")
        timeout = data.get("timeout_seconds")
        if not isinstance(command, str) or not command.strip():
            raise ValueError(f"{name}.command must be a non-empty string")
        if not isinstance(timeout, int) or timeout <= 0:
            raise ValueError(f"{name}.timeout_seconds must be a positive integer")
        return StepConfig(name=name, command=command.strip(), timeout_seconds=timeout)

    cleanup_keep_days = payload.get("cleanup_keep_days", 30)
    if not isinstance(cleanup_keep_days, int) or cleanup_keep_days <= 0:
        raise ValueError("cleanup_keep_days must be a positive integer")
    return OrchestratorConfig(
        task_step=_parse_step(task, "task_step"),
        review_step=_parse_step(review, "review_step"),
        cleanup_keep_days=cleanup_keep_days,
    )


class NightlyOrchestrator:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root.resolve()

    def _run_step(
        self, step: StepConfig, extra_env: dict[str, str] | None = None
    ) -> StepResult:
        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        started = monotonic()
        try:
            completed = subprocess.run(
                step.command,
                shell=True,
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                timeout=step.timeout_seconds,
                env=env,
            )
            duration_ms = int((monotonic() - started) * 1000)
            state = "completed" if completed.returncode == 0 else "failed"
            return StepResult(
                name=step.name,
                command=step.command,
                exit_code=completed.returncode,
                duration_ms=duration_ms,
                timed_out=False,
                stdout=completed.stdout,
                stderr=completed.stderr,
                state=state,
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((monotonic() - started) * 1000)
            return StepResult(
                name=step.name,
                command=step.command,
                exit_code=124,
                duration_ms=duration_ms,
                timed_out=True,
                stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
                stderr=(exc.stderr or "") if isinstance(exc.stderr, str) else "",
                state="timeout",
            )

    def _derive_outcome(self, task_step: StepResult, review_step: StepResult | None) -> str:
        if task_step.timed_out:
            return "timeout"
        if task_step.exit_code == 0:
            if review_step is not None and review_step.timed_out:
                return "timeout"
            if review_step is not None and review_step.exit_code != 0:
                return "agent_error"
            return "pr_opened"
        return EXIT_CODE_OUTCOME_MAP.get(task_step.exit_code, "agent_error")

    @staticmethod
    def _dry_run_step(step: StepConfig) -> StepResult:
        return StepResult(
            name=step.name,
            command=step.command,
            exit_code=0,
            duration_ms=0,
            timed_out=False,
            stdout="",
            stderr="skipped in dry-run phase (write_mode=false)",
            state="skipped_dry_run",
        )

    def run(
        self,
        *,
        config: OrchestratorConfig,
        logs_repo_root: Path,
        run_id: str | None = None,
        phase: PhaseSettings | None = None,
    ) -> tuple[NightlyRunResult, RunContext]:
        run_context = create_run_context(
            repo_root=self.repo_root,
            logs_repo_root=logs_repo_root,
            run_id=run_id,
        )
        prune_verbose_artifacts(logs_repo_root=logs_repo_root, keep_days=config.cleanup_keep_days)

        extra_env: dict[str, str] = {
            "COMPOUND_RUN_ID": run_context.run_id,
            "COMPOUND_LOGS_REPO_ROOT": str(logs_repo_root.resolve()),
            "COMPOUND_REPO_ROOT": str(self.repo_root),
        }
        if phase is not None:
            extra_env["COMPOUND_PHASE"] = phase.phase
            extra_env["COMPOUND_WRITE_MODE"] = str(phase.write_mode).lower()

        start_time = datetime.now(UTC).isoformat()
        state_transitions = ["run_started"]
        if phase is not None:
            state_transitions.append(f"phase_{phase.phase}")
        state_transitions.append("task_step_started")

        write_mode = phase.write_mode if phase is not None else True
        if write_mode:
            task_result = self._run_step(config.task_step, extra_env=extra_env)
        else:
            task_result = self._dry_run_step(config.task_step)
        state_transitions.append(f"task_step_{task_result.state}")

        review_result: StepResult | None = None
        if not task_result.timed_out:
            state_transitions.append("review_step_started")
            if write_mode:
                review_result = self._run_step(config.review_step, extra_env=extra_env)
            else:
                review_result = self._dry_run_step(config.review_step)
            state_transitions.append(f"review_step_{review_result.state}")

        if not write_mode:
            outcome = "dry_run"
        else:
            outcome = self._derive_outcome(task_step=task_result, review_step=review_result)
        state_transitions.append(f"run_{outcome}")
        end_time = datetime.now(UTC).isoformat()
        result = NightlyRunResult(
            run_id=run_context.run_id,
            start_time=start_time,
            end_time=end_time,
            outcome=outcome,
            state_transitions=state_transitions,
            task_step=task_result,
            review_step=review_result,
            phase=phase.phase if phase is not None else None,
            write_mode=phase.write_mode if phase is not None else None,
            pr_mode=phase.pr_mode if phase is not None else None,
        )
        summary_path = run_context.artifact_path("run-summary.json")
        summary_payload = result.as_dict()
        redacted_payload, redaction_summary = redact_payload(summary_payload)
        if not isinstance(redacted_payload, dict):
            raise RuntimeError("redacted run summary payload must remain a dict")
        redacted_payload["secrets_redacted"] = {
            "count": redaction_summary.count,
            "categories": redaction_summary.categories,
        }
        summary_path.write_text(json.dumps(redacted_payload, indent=2), encoding="utf-8")
        return result, run_context
