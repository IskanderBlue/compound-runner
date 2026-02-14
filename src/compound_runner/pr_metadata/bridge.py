"""Build minimal, non-sensitive metadata for public PR bodies."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class GateSummary:
    required_passed: bool
    limits_passed: bool
    pr_allowed: bool
    failed_required_gates: list[str]
    limit_failures: list[str]

    @staticmethod
    def from_gate_results_json(path: Path) -> "GateSummary":
        payload = json.loads(path.read_text(encoding="utf-8"))
        failed_required = [
            gate["name"]
            for gate in payload.get("gate_results", [])
            if gate.get("required") and not gate.get("passed")
        ]
        return GateSummary(
            required_passed=bool(payload.get("all_required_gates_passed", False)),
            limits_passed=bool(payload.get("all_limits_passed", False)),
            pr_allowed=bool(payload.get("pr_allowed", False)),
            failed_required_gates=failed_required,
            limit_failures=list(payload.get("limit_failures", [])),
        )


@dataclass(frozen=True, slots=True)
class RunMetadata:
    run_id: str
    commit_shas: list[str]
    gate_summary: GateSummary


class PRMetadataBridge:
    """Render minimal public PR metadata from run artifacts."""

    @staticmethod
    def render_body(meta: RunMetadata, repo_url: str) -> str:
        commit_lines = []
        for sha in meta.commit_shas:
            commit_lines.append(f"- [{sha[:12]}]({repo_url}/commit/{sha})")
        commits_block = "\n".join(commit_lines) if commit_lines else "- (none)"

        failed_gates = ", ".join(meta.gate_summary.failed_required_gates) or "none"
        limit_failures = "; ".join(meta.gate_summary.limit_failures) or "none"

        return (
            "## Nightly Automation Metadata\n\n"
            f"- run_id: `{meta.run_id}`\n"
            f"- required_gates_passed: `{meta.gate_summary.required_passed}`\n"
            f"- limits_passed: `{meta.gate_summary.limits_passed}`\n"
            f"- pr_allowed: `{meta.gate_summary.pr_allowed}`\n"
            f"- failed_required_gates: `{failed_gates}`\n"
            f"- limit_failures: `{limit_failures}`\n\n"
            "### Commits\n"
            f"{commits_block}\n\n"
            "_This PR body intentionally excludes raw logs, transcripts, and artifacts._\n"
        )

    @staticmethod
    def write_body(path: Path, body: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
