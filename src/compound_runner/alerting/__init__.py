"""GitHub issue alerting for nightly automation events."""

from .notifier import AlertEvent, GitHubIssueNotifier

__all__ = ["AlertEvent", "GitHubIssueNotifier"]
