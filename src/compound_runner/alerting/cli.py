"""CLI for nightly alert comments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .notifier import AlertEvent, AlertPayload, GitHubIssueNotifier


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Publish nightly alert issue comment")
    parser.add_argument("--event", type=str, required=True, choices=[event.value for event in AlertEvent])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--details-json", type=Path, required=True)
    parser.add_argument("--repo", type=str, required=True, help="GitHub repo (owner/name)")
    parser.add_argument("--issue-number", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    details = json.loads(args.details_json.read_text(encoding="utf-8"))
    payload = AlertPayload(
        run_id=args.run_id,
        event=AlertEvent(args.event),
        details=details,
    )
    notifier = GitHubIssueNotifier()
    comment = notifier.publish_issue_comment(
        payload=payload,
        repo=args.repo,
        issue_number=args.issue_number,
        dry_run=args.dry_run,
    )
    if comment is not None:
        print(comment)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
