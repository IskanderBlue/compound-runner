"""Configurable quality-gates runner with execution limit checks."""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class GateDefinition:
    name: str
    command: str
    required: bool


@dataclass(frozen=True, slots=True)
class GateResult:
    name: str
    command: str
    required: bool
    exit_code: int
    passed: bool
    duration_ms: int
    stdout: str
    stderr: str


@dataclass(frozen=True, slots=True)
class ExecutionLimits:
    max_files_changed: int | None = None
    max_loc_delta: int | None = None
    max_new_files: int | None = None
    max_single_file_loc_change: int | None = None


@dataclass(frozen=True, slots=True)
class DiffMetrics:
    files_changed: int
    loc_added: int
    loc_removed: int
    loc_delta: int
    new_files: int
    max_single_file_loc_change: int


@dataclass(frozen=True, slots=True)
class QualityGatesSummary:
    gate_results: list[GateResult]
    execution_limits: ExecutionLimits
    diff_metrics: DiffMetrics
    limit_failures: list[str]
    all_required_gates_passed: bool
    all_limits_passed: bool

    @property
    def pr_allowed(self) -> bool:
        return self.all_required_gates_passed and self.all_limits_passed

    def as_dict(self) -> dict[str, object]:
        return {
            "gate_results": [
                {
                    "name": gate.name,
                    "command": gate.command,
                    "required": gate.required,
                    "exit_code": gate.exit_code,
                    "passed": gate.passed,
                    "duration_ms": gate.duration_ms,
                    "stdout": gate.stdout,
                    "stderr": gate.stderr,
                }
                for gate in self.gate_results
            ],
            "execution_limits": {
                "max_files_changed": self.execution_limits.max_files_changed,
                "max_loc_delta": self.execution_limits.max_loc_delta,
                "max_new_files": self.execution_limits.max_new_files,
                "max_single_file_loc_change": self.execution_limits.max_single_file_loc_change,
            },
            "diff_metrics": {
                "files_changed": self.diff_metrics.files_changed,
                "loc_added": self.diff_metrics.loc_added,
                "loc_removed": self.diff_metrics.loc_removed,
                "loc_delta": self.diff_metrics.loc_delta,
                "new_files": self.diff_metrics.new_files,
                "max_single_file_loc_change": self.diff_metrics.max_single_file_loc_change,
            },
            "limit_failures": self.limit_failures,
            "all_required_gates_passed": self.all_required_gates_passed,
            "all_limits_passed": self.all_limits_passed,
            "pr_allowed": self.pr_allowed,
        }


def load_config(config_path: Path) -> tuple[list[GateDefinition], ExecutionLimits]:
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    gates_raw = raw.get("gates")
    if not isinstance(gates_raw, list) or not gates_raw:
        raise ValueError("quality-gates config requires non-empty 'gates' list")

    gates: list[GateDefinition] = []
    for item in gates_raw:
        if not isinstance(item, dict):
            raise ValueError("each gate entry must be an object")
        name = item.get("name")
        command = item.get("command")
        required = item.get("required", True)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("gate.name must be a non-empty string")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("gate.command must be a non-empty string")
        if not isinstance(required, bool):
            raise ValueError("gate.required must be a boolean")
        gates.append(GateDefinition(name=name.strip(), command=command.strip(), required=required))

    limits_raw = raw.get("limits", {})
    if not isinstance(limits_raw, dict):
        raise ValueError("limits must be an object")

    def _int_or_none(key: str) -> int | None:
        value = limits_raw.get(key)
        if value is None:
            return None
        if not isinstance(value, int) or value < 0:
            raise ValueError(f"limits.{key} must be a non-negative integer")
        return value

    limits = ExecutionLimits(
        max_files_changed=_int_or_none("max_files_changed"),
        max_loc_delta=_int_or_none("max_loc_delta"),
        max_new_files=_int_or_none("max_new_files"),
        max_single_file_loc_change=_int_or_none("max_single_file_loc_change"),
    )
    return gates, limits


class QualityGatesRunner:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root

    def _run_command(self, command: str) -> tuple[int, str, str, int]:
        started = time.monotonic()
        completed = subprocess.run(
            command,
            shell=True,
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        return completed.returncode, completed.stdout, completed.stderr, duration_ms

    def _collect_diff_metrics(self) -> DiffMetrics:
        numstat = subprocess.run(
            "git diff --numstat",
            shell=True,
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if numstat.returncode != 0:
            raise RuntimeError(f"failed to collect git numstat: {numstat.stderr.strip()}")

        files_changed = 0
        loc_added = 0
        loc_removed = 0
        max_single_file_delta = 0
        for line in numstat.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            added_token, removed_token = parts[0], parts[1]
            files_changed += 1
            if added_token.isdigit():
                loc_added += int(added_token)
            if removed_token.isdigit():
                loc_removed += int(removed_token)
            single_delta = 0
            if added_token.isdigit():
                single_delta += int(added_token)
            if removed_token.isdigit():
                single_delta += int(removed_token)
            if single_delta > max_single_file_delta:
                max_single_file_delta = single_delta

        new_files_cmd = subprocess.run(
            "git diff --name-status --diff-filter=A",
            shell=True,
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if new_files_cmd.returncode != 0:
            raise RuntimeError(f"failed to collect git new files: {new_files_cmd.stderr.strip()}")

        new_files = sum(1 for line in new_files_cmd.stdout.splitlines() if line.strip())
        return DiffMetrics(
            files_changed=files_changed,
            loc_added=loc_added,
            loc_removed=loc_removed,
            loc_delta=loc_added + loc_removed,
            new_files=new_files,
            max_single_file_loc_change=max_single_file_delta,
        )

    def _check_limits(self, limits: ExecutionLimits, metrics: DiffMetrics) -> list[str]:
        failures: list[str] = []
        if limits.max_files_changed is not None and metrics.files_changed > limits.max_files_changed:
            failures.append(
                f"max_files_changed exceeded: {metrics.files_changed} > {limits.max_files_changed}"
            )
        if limits.max_loc_delta is not None and metrics.loc_delta > limits.max_loc_delta:
            failures.append(f"max_loc_delta exceeded: {metrics.loc_delta} > {limits.max_loc_delta}")
        if limits.max_new_files is not None and metrics.new_files > limits.max_new_files:
            failures.append(f"max_new_files exceeded: {metrics.new_files} > {limits.max_new_files}")
        if (
            limits.max_single_file_loc_change is not None
            and metrics.max_single_file_loc_change > limits.max_single_file_loc_change
        ):
            failures.append(
                "max_single_file_loc_change exceeded: "
                f"{metrics.max_single_file_loc_change} > {limits.max_single_file_loc_change}"
            )
        return failures

    def run(self, gates: list[GateDefinition], limits: ExecutionLimits) -> QualityGatesSummary:
        results: list[GateResult] = []
        for gate in gates:
            exit_code, stdout, stderr, duration_ms = self._run_command(gate.command)
            results.append(
                GateResult(
                    name=gate.name,
                    command=gate.command,
                    required=gate.required,
                    exit_code=exit_code,
                    passed=exit_code == 0,
                    duration_ms=duration_ms,
                    stdout=stdout,
                    stderr=stderr,
                )
            )

        metrics = self._collect_diff_metrics()
        limit_failures = self._check_limits(limits=limits, metrics=metrics)
        all_required_passed = all(result.passed for result in results if result.required)
        all_limits_passed = len(limit_failures) == 0
        return QualityGatesSummary(
            gate_results=results,
            execution_limits=limits,
            diff_metrics=metrics,
            limit_failures=limit_failures,
            all_required_gates_passed=all_required_passed,
            all_limits_passed=all_limits_passed,
        )

    @staticmethod
    def write_summary(summary_path: Path, summary: QualityGatesSummary) -> None:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps(summary.as_dict(), indent=2), encoding="utf-8")
