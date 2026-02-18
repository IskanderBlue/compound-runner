"""Git branch and draft PR operations for instruction update proposals."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime

from compound_runner.contradiction_checker.checker import ContradictionReport

BRANCH_PREFIX = "automation/instruction-update"


@dataclass(frozen=True, slots=True)
class PRResult:
    branch: str
    pr_url: str | None
    outcome: str


def _run_git(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_gh(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def create_branch(repo_root: str, run_id: str) -> str:
    """Create and switch to a new instruction-update branch."""
    date_stamp = datetime.now(UTC).strftime("%Y%m%d")
    branch = f"{BRANCH_PREFIX}/{date_stamp}-{run_id[:16]}"

    if branch in ("main", "master"):
        raise RuntimeError("Refusing to create branch named main/master")

    result = _run_git(["switch", "-c", branch], cwd=repo_root)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to create branch {branch}: {result.stderr.strip()}")
    return branch


def commit_and_push(repo_root: str, branch: str, run_id: str) -> None:
    """Stage instruction files, commit, and push."""
    _run_git(["add", "AGENTS.md", "CLAUDE.md"], cwd=repo_root)

    status = _run_git(["diff", "--cached", "--name-only"], cwd=repo_root)
    if not status.stdout.strip():
        return

    msg = f"automation: propose instruction updates (run {run_id})"
    result = _run_git(["commit", "-m", msg], cwd=repo_root)
    if result.returncode != 0:
        raise RuntimeError(f"Commit failed: {result.stderr.strip()}")

    push = _run_git(["push", "origin", branch], cwd=repo_root)
    if push.returncode != 0:
        raise RuntimeError(f"Push failed: {push.stderr.strip()}")


def build_pr_body(
    run_id: str,
    runs_scanned: list[str],
    safe_count: int,
    conflict_count: int,
    contradiction_report: ContradictionReport | None,
) -> str:
    """Build a PR body listing all proposals with their classification."""
    lines = [
        "## Nightly Instruction Update Proposal",
        "",
        f"- **run_id**: `{run_id}`",
        f"- **sessions scanned**: {len(runs_scanned)}",
        f"- **safe_to_apply rules**: {safe_count}",
        f"- **needs_human_review conflicts**: {conflict_count}",
        "",
    ]

    if contradiction_report and contradiction_report.findings:
        safe_findings = [f for f in contradiction_report.findings if f.classification == "safe_to_apply"]
        conflict_findings = [f for f in contradiction_report.findings if f.classification == "needs_human_review"]

        if safe_findings:
            lines.append("### ✅ Safe to Apply")
            lines.append("")
            for finding in safe_findings:
                lines.append(f"- {finding.proposed_rule}")
                if finding.existing_rule_ref:
                    lines.append(f"  - _Related to: {finding.existing_rule_ref}_")
            lines.append("")

        if conflict_findings:
            lines.append("### ⚠️ Needs Human Review")
            lines.append("")
            for finding in conflict_findings:
                lines.append(f"- **Proposed**: {finding.proposed_rule}")
                if finding.existing_rule_ref:
                    lines.append(f"  - **Conflicts with**: {finding.existing_rule_ref}")
                lines.append(f"  - **Reason**: {finding.reason}")
                if finding.suggested_merged_wording:
                    lines.append(f"  - **Suggested**: {finding.suggested_merged_wording}")
                lines.append("")

    lines.append("### Runs Analyzed")
    for rid in runs_scanned:
        lines.append(f"- `{rid}`")
    lines.append("")
    lines.append("_All proposals are included in the diff. Rules marked ✅ passed")
    lines.append("contradiction checks. Rules marked ⚠️ may conflict with existing")
    lines.append("guidance — review before merging or remove from the diff._")
    return "\n".join(lines)


def open_draft_pr(
    repo_root: str,
    branch: str,
    pr_body: str,
    run_id: str,
) -> PRResult:
    """Open a draft PR with the instruction update proposal."""
    title = f"[Nightly] Instruction updates ({run_id[:16]})"

    result = _run_gh(
        [
            "pr", "create",
            "--draft",
            "--title", title,
            "--body", pr_body,
            "--head", branch,
        ],
        cwd=repo_root,
    )
    if result.returncode != 0:
        return PRResult(
            branch=branch, pr_url=None, outcome=f"pr_create_failed: {result.stderr.strip()}"
        )

    pr_url = result.stdout.strip()
    return PRResult(branch=branch, pr_url=pr_url, outcome="pr_opened")
