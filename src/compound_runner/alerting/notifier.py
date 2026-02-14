"""Render and publish GitHub issue comments for nightly events."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from enum import StrEnum

from compound_runner.observability.redaction import redact_text


class AlertEvent(StrEnum):
    DRAFT_PR_OPENED = "draft_pr_opened"
    GATE_FAILED = "gate_failed"
    HARD_BLOCK_TRIGGERED = "hard_block_triggered"
    LIMIT_EXCEEDED = "limit_exceeded"
    RUN_ERROR = "run_error"
    SECRETS_REDACTED = "secrets_redacted"
    CLEAN_NO_PR = "clean_no_pr"


@dataclass(frozen=True, slots=True)
class AlertPayload:
    run_id: str
    event: AlertEvent
    details: dict[str, object]


class GitHubIssueNotifier:
    """Single-comment alert publisher with silent-success policy."""

    def render_comment(self, payload: AlertPayload) -> str | None:
        if payload.event == AlertEvent.CLEAN_NO_PR:
            return None

        details = payload.details
        lines = [f"Nightly Automation Alert (`run_id`: `{payload.run_id}`)"]

        if payload.event == AlertEvent.DRAFT_PR_OPENED:
            lines.append(f"Draft PR opened: {details.get('pr_url', '(missing)')}")
            lines.append(f"Summary: {details.get('summary', '(none)')}")
        elif payload.event == AlertEvent.GATE_FAILED:
            lines.append(f"Quality gate failed: {details.get('gate', '(unknown)')}")
            lines.append(f"Snippet: {details.get('snippet', '(none)')}")
        elif payload.event == AlertEvent.HARD_BLOCK_TRIGGERED:
            lines.append(f"Hard-block triggered: {details.get('command', '(unknown)')}")
            lines.append(f"Reason: {details.get('reason', '(none)')}")
        elif payload.event == AlertEvent.LIMIT_EXCEEDED:
            lines.append(f"Limit exceeded: {details.get('limit', '(unknown)')}")
            lines.append(f"Value: {details.get('value', '(none)')}")
        elif payload.event == AlertEvent.RUN_ERROR:
            lines.append(f"Run error: {details.get('error_type', '(unknown)')}")
            lines.append("Last commands:")
            lines.append(str(details.get("commands_tail", "(none)")))
        elif payload.event == AlertEvent.SECRETS_REDACTED:
            lines.append(
                "Secrets redacted: "
                f"{details.get('count', 0)} ({details.get('categories', '(none)')})"
            )
        else:
            lines.append(f"Unhandled event payload: {payload.event}")

        raw = "\n".join(lines)
        redacted, _summary = redact_text(raw)
        return redacted

    def publish_issue_comment(
        self,
        *,
        payload: AlertPayload,
        repo: str,
        issue_number: int,
        dry_run: bool = False,
    ) -> str | None:
        comment = self.render_comment(payload)
        if comment is None:
            return None
        if dry_run:
            return comment

        subprocess.run(
            [
                "gh",
                "issue",
                "comment",
                str(issue_number),
                "--repo",
                repo,
                "--body",
                comment,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return comment
