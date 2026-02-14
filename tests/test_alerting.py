from compound_runner.alerting.notifier import AlertEvent, AlertPayload, GitHubIssueNotifier


def test_clean_success_is_silent() -> None:
    notifier = GitHubIssueNotifier()
    payload = AlertPayload(run_id="run_1", event=AlertEvent.CLEAN_NO_PR, details={})
    assert notifier.render_comment(payload) is None


def test_non_silent_event_renders_single_comment_with_run_id() -> None:
    notifier = GitHubIssueNotifier()
    payload = AlertPayload(
        run_id="run_123",
        event=AlertEvent.GATE_FAILED,
        details={"gate": "pytest", "snippet": "1 failed, 20 passed"},
    )
    comment = notifier.render_comment(payload)
    assert comment is not None
    assert "run_123" in comment
    assert "Quality gate failed" in comment


def test_comment_redacts_secrets() -> None:
    notifier = GitHubIssueNotifier()
    payload = AlertPayload(
        run_id="run_secret",
        event=AlertEvent.HARD_BLOCK_TRIGGERED,
        details={"command": "echo token=ghp_12345678901234567890", "reason": "blocked"},
    )
    comment = notifier.render_comment(payload)
    assert comment is not None
    assert "ghp_12345678901234567890" not in comment
