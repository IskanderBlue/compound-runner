"""Tests for the compound review module."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from compound_runner.review.extract import (
    ExtractionResult,
    InstructionProposal,
    Learning,
    _dedupe_proposals,
    _is_noise,
    extract_from_commands_log,
    extract_from_explicit_learnings,
    extract_from_transcript,
    heuristic_extract,
)
from compound_runner.review.learnings_writer import (
    append_learning,
    read_explicit_learnings,
)
from compound_runner.review.logs_scan import (
    RunArtifacts,
    ScanCursor,
    load_scan_cursor,
    save_scan_cursor,
    scan_recent_runs,
)
from compound_runner.review.pr import build_pr_body
from compound_runner.review.runner import CompoundReviewRunner, ReviewResult
from compound_runner.review.update_instructions import (
    ClassifiedProposal,
    SECTION_MARKER_END,
    SECTION_MARKER_START,
    stage_proposals,
)


# --- helpers ---


def _make_run_summary(
    tmp_path: Path,
    run_id: str,
    date_str: str,
    outcome: str = "pr_opened",
    start_time: datetime | None = None,
    task: str = "test task",
) -> Path:
    date_dir = tmp_path / date_str
    run_dir = date_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ts = start_time or datetime.now(UTC)
    summary = {
        "run_id": run_id,
        "start_time": ts.isoformat(),
        "outcome": outcome,
        "task": task,
    }
    (run_dir / "run-summary.json").write_text(json.dumps(summary), encoding="utf-8")
    return run_dir


def _make_run_artifacts(
    tmp_path: Path, run_id: str = "run_test", **kwargs: object
) -> RunArtifacts:
    return RunArtifacts(
        run_id=run_id,
        run_date="2025-06-15",
        outcome="pr_opened",
        task="test",
        summary_path=tmp_path / "summary.json",
        transcript_path=kwargs.get("transcript_path"),
        commands_log_path=kwargs.get("commands_log_path"),
        explicit_learnings_path=kwargs.get("explicit_learnings_path"),
    )


# --- logs_scan tests ---


def test_scan_finds_recent_runs(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    _make_run_summary(tmp_path, "run_001", "2025-06-15", start_time=now - timedelta(hours=2))
    runs = scan_recent_runs(tmp_path, since_hours=24, now=now)
    assert len(runs) == 1
    assert runs[0].run_id == "run_001"


def test_scan_excludes_old_runs(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    _make_run_summary(tmp_path, "run_old", "2025-06-13", start_time=now - timedelta(hours=50))
    runs = scan_recent_runs(tmp_path, since_hours=24, now=now)
    assert len(runs) == 0


def test_scan_excludes_failed_outcomes(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    _make_run_summary(
        tmp_path, "run_fail", "2025-06-15", outcome="agent_error", start_time=now - timedelta(hours=1)
    )
    runs = scan_recent_runs(tmp_path, since_hours=24, now=now)
    assert len(runs) == 0


def test_scan_empty_dir(tmp_path: Path) -> None:
    runs = scan_recent_runs(tmp_path, since_hours=24)
    assert runs == []


def test_scan_detects_transcript(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    run_dir = _make_run_summary(tmp_path, "run_t", "2025-06-15", start_time=now - timedelta(hours=1))
    (run_dir / "agent-transcript.jsonl").write_text("{}\n", encoding="utf-8")
    runs = scan_recent_runs(tmp_path, since_hours=24, now=now)
    assert runs[0].transcript_path is not None


def test_scan_since_override(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    _make_run_summary(tmp_path, "run_old", "2025-06-14", start_time=now - timedelta(hours=30))
    _make_run_summary(tmp_path, "run_new", "2025-06-15", start_time=now - timedelta(hours=2))
    # since_hours=24 would exclude the old run, but since= overrides
    runs = scan_recent_runs(tmp_path, since=now - timedelta(hours=48), now=now)
    assert len(runs) == 2


def test_scan_detects_explicit_learnings(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    run_dir = _make_run_summary(tmp_path, "run_el", "2025-06-15", start_time=now - timedelta(hours=1))
    (run_dir / "explicit-learnings.jsonl").write_text(
        json.dumps({"text": "test", "target_file": "AGENTS.md"}) + "\n", encoding="utf-8"
    )
    runs = scan_recent_runs(tmp_path, since_hours=24, now=now)
    assert runs[0].explicit_learnings_path is not None


# --- scan cursor tests ---


def test_cursor_round_trip(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    save_scan_cursor(tmp_path, "/repo/path", ScanCursor(last_scan=now, last_run_id="run_abc"))
    loaded = load_scan_cursor(tmp_path, "/repo/path")
    assert loaded is not None
    assert loaded.last_scan == now
    assert loaded.last_run_id == "run_abc"


def test_cursor_missing_returns_none(tmp_path: Path) -> None:
    assert load_scan_cursor(tmp_path, "/missing") is None


def test_cursor_preserves_other_repos(tmp_path: Path) -> None:
    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    save_scan_cursor(tmp_path, "/repo/a", ScanCursor(last_scan=now, last_run_id="run_a"))
    save_scan_cursor(tmp_path, "/repo/b", ScanCursor(last_scan=now, last_run_id="run_b"))
    assert load_scan_cursor(tmp_path, "/repo/a") is not None
    assert load_scan_cursor(tmp_path, "/repo/b") is not None


# --- learnings_writer tests ---


def test_append_and_read_learnings(tmp_path: Path) -> None:
    append_learning(tmp_path, "Always run lint first", run_id="run1")
    append_learning(tmp_path, "Prefer CLAUDE.md for prompts", target_file="CLAUDE.md", run_id="run1")
    learnings = read_explicit_learnings(tmp_path)
    assert len(learnings) == 2
    assert learnings[0].text == "Always run lint first"
    assert learnings[0].target_file == "AGENTS.md"
    assert learnings[1].target_file == "CLAUDE.md"


def test_append_rejects_empty_text(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="empty"):
        append_learning(tmp_path, "  ", run_id="run1")


def test_append_rejects_bad_target(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="target_file"):
        append_learning(tmp_path, "some rule", target_file="README.md", run_id="run1")


def test_read_empty_dir(tmp_path: Path) -> None:
    assert read_explicit_learnings(tmp_path) == []


# --- extract tests ---


def test_is_noise() -> None:
    assert _is_noise("  1: some file content")
    assert _is_noise("  --------")
    assert _is_noise("  $ echo hello")
    assert not _is_noise("Learning: always run lint before tests")


def test_extract_from_transcript_heuristic(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        json.dumps({"content": "Learning: always run ruff before pytest"}) + "\n"
        + json.dumps({"content": "This is normal output"}) + "\n"
        + json.dumps({"content": "Note for future runs: check AGENTS.md before starting"}) + "\n",
        encoding="utf-8",
    )
    run = _make_run_artifacts(tmp_path, transcript_path=transcript)
    learnings, proposals = extract_from_transcript(run)
    assert len(learnings) >= 1
    assert any("ruff" in l.text for l in learnings)
    assert len(proposals) >= 1


def test_extract_from_transcript_no_file(tmp_path: Path) -> None:
    run = _make_run_artifacts(tmp_path)
    learnings, proposals = extract_from_transcript(run)
    assert learnings == []
    assert proposals == []


def test_extract_from_commands_log(tmp_path: Path) -> None:
    log = tmp_path / "commands.log"
    log.write_text(
        json.dumps({
            "command": "git push --force origin main",
            "outcome": "policy_blocked",
            "reason_code": "HARD_GIT_PUSH_FORCE",
        }) + "\n",
        encoding="utf-8",
    )
    run = _make_run_artifacts(tmp_path, commands_log_path=log)
    learnings = extract_from_commands_log(run)
    assert len(learnings) == 1
    assert "HARD_GIT_PUSH_FORCE" in learnings[0].text


def test_extract_from_explicit_learnings(tmp_path: Path) -> None:
    learnings_path = tmp_path / "explicit-learnings.jsonl"
    learnings_path.write_text(
        json.dumps({
            "text": "Always validate schema before saving",
            "target_file": "AGENTS.md",
            "timestamp": "2025-06-15T01:00:00+00:00",
            "source": "agent_explicit",
            "run_id": "run_exp",
        }) + "\n",
        encoding="utf-8",
    )
    run = _make_run_artifacts(tmp_path, run_id="run_exp", explicit_learnings_path=learnings_path)
    learnings, proposals = extract_from_explicit_learnings(run)
    assert len(learnings) == 1
    assert len(proposals) == 1
    assert proposals[0].proposed_rule == "Always validate schema before saving"
    assert proposals[0].source_run_id == "run_exp"


def test_heuristic_extract_includes_explicit(tmp_path: Path) -> None:
    learnings_path = tmp_path / "explicit-learnings.jsonl"
    learnings_path.write_text(
        json.dumps({
            "text": "Always check return codes from subprocess",
            "target_file": "AGENTS.md",
            "timestamp": "2025-06-15T01:00:00+00:00",
            "source": "agent_explicit",
            "run_id": "run_both",
        }) + "\n",
        encoding="utf-8",
    )
    run = _make_run_artifacts(tmp_path, run_id="run_both", explicit_learnings_path=learnings_path)
    result = heuristic_extract([run])
    assert any("subprocess" in p.proposed_rule for p in result.proposals)


def test_dedupe_proposals() -> None:
    p1 = InstructionProposal("AGENTS.md", "Always lint first", ["ref1"], "run1")
    p2 = InstructionProposal("AGENTS.md", "always lint first", ["ref2"], "run2")
    p3 = InstructionProposal("AGENTS.md", "Never force push", ["ref3"], "run3")
    result = _dedupe_proposals([p1, p2, p3])
    assert len(result) == 2


def test_determines_claude_target(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        json.dumps({"content": "Learning: add this rule to CLAUDE.md for better prompts"}) + "\n",
        encoding="utf-8",
    )
    run = _make_run_artifacts(tmp_path, run_id="run_claude", transcript_path=transcript)
    _, proposals = extract_from_transcript(run)
    assert any(p.target_file == "CLAUDE.md" for p in proposals)


# --- update_instructions (stage_proposals) tests ---


def test_stage_proposals_creates_section(tmp_path: Path) -> None:
    agents_md = tmp_path / "AGENTS.md"
    agents_md.write_text("# AGENTS\n\nExisting content.\n", encoding="utf-8")

    classified = [
        ClassifiedProposal(
            proposal=InstructionProposal("AGENTS.md", "Always run lint before tests", ["ref1"], "run1"),
            classification="safe_to_apply",
        ),
    ]
    results = stage_proposals(tmp_path, classified, "run1")
    assert len(results) == 1
    assert results[0].rules_written == 1

    content = agents_md.read_text(encoding="utf-8")
    assert SECTION_MARKER_START in content
    assert SECTION_MARKER_END in content
    assert "Always run lint before tests" in content
    assert "Existing content." in content
    assert "✅" in content


def test_stage_proposals_includes_conflicts(tmp_path: Path) -> None:
    agents_md = tmp_path / "AGENTS.md"
    agents_md.write_text("# AGENTS\n", encoding="utf-8")

    classified = [
        ClassifiedProposal(
            proposal=InstructionProposal("AGENTS.md", "Safe rule", ["ref1"], "run1"),
            classification="safe_to_apply",
        ),
        ClassifiedProposal(
            proposal=InstructionProposal("AGENTS.md", "Conflicting rule", ["ref2"], "run1"),
            classification="needs_human_review",
        ),
    ]
    results = stage_proposals(tmp_path, classified, "run1")
    content = agents_md.read_text(encoding="utf-8")
    assert "Safe rule" in content
    assert "Conflicting rule" in content
    assert "✅" in content
    assert "⚠️ needs review" in content
    assert results[0].rules_written == 2


def test_stage_proposals_replaces_section(tmp_path: Path) -> None:
    agents_md = tmp_path / "AGENTS.md"
    agents_md.write_text(
        f"# AGENTS\n\n{SECTION_MARKER_START}\n## Automation Learnings\n\n"
        f"- Old rule\n\n{SECTION_MARKER_END}\n",
        encoding="utf-8",
    )
    classified = [
        ClassifiedProposal(
            proposal=InstructionProposal("AGENTS.md", "New rule replaces old", ["ref1"], "run2"),
            classification="safe_to_apply",
        ),
    ]
    stage_proposals(tmp_path, classified, "run2")
    content = agents_md.read_text(encoding="utf-8")
    assert "New rule replaces old" in content
    assert "Old rule" not in content


def test_stage_proposals_creates_file(tmp_path: Path) -> None:
    classified = [
        ClassifiedProposal(
            proposal=InstructionProposal("CLAUDE.md", "Some claude rule", ["ref1"], "run3"),
            classification="safe_to_apply",
        ),
    ]
    results = stage_proposals(tmp_path, classified, "run3")
    assert (tmp_path / "CLAUDE.md").exists()
    assert results[0].rules_written == 1


def test_stage_proposals_caps_at_max(tmp_path: Path) -> None:
    agents_md = tmp_path / "AGENTS.md"
    agents_md.write_text("# AGENTS\n", encoding="utf-8")

    classified = [
        ClassifiedProposal(
            proposal=InstructionProposal("AGENTS.md", f"Rule number {i}", [f"ref{i}"], f"run{i}"),
            classification="safe_to_apply",
        )
        for i in range(15)
    ]
    results = stage_proposals(tmp_path, classified, "run_cap")
    assert results[0].rules_written == 10
    assert results[0].rules_skipped == 5


# --- pr tests ---


def test_build_pr_body_basic() -> None:
    body = build_pr_body(
        run_id="run_abc",
        runs_scanned=["run_001", "run_002"],
        safe_count=3,
        conflict_count=1,
        contradiction_report=None,
    )
    assert "run_abc" in body
    assert "sessions scanned**: 2" in body
    assert "safe_to_apply rules**: 3" in body


def test_build_pr_body_with_all_classifications() -> None:
    from compound_runner.contradiction_checker.checker import ContradictionReport, RuleFinding

    report = ContradictionReport(
        findings=[
            RuleFinding(
                classification="safe_to_apply",
                existing_rule_ref=None,
                proposed_rule="Always check types",
                reason="no conflicting rule",
                conflict_type=None,
                suggested_merged_wording=None,
            ),
            RuleFinding(
                classification="needs_human_review",
                existing_rule_ref="AGENTS.md:5 Never force push",
                proposed_rule="Force push is fine for feature branches",
                reason="proposed rule appears to negate an existing directive",
                conflict_type="negation",
                suggested_merged_wording="Keep never force push for protected branches",
            ),
        ]
    )
    body = build_pr_body(
        run_id="run_all",
        runs_scanned=["run_x"],
        safe_count=1,
        conflict_count=1,
        contradiction_report=report,
    )
    assert "Safe to Apply" in body
    assert "Always check types" in body
    assert "Needs Human Review" in body
    assert "Force push is fine for feature branches" in body
    assert "All proposals are included in the diff" in body


# --- runner integration tests ---


def test_runner_no_runs(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    runner = CompoundReviewRunner(repo_root=repo_root, logs_repo_root=logs_root)
    result = runner.run(run_id="run_empty", dry_run=True)
    assert result.runs_scanned == []
    assert result.proposals_count == 0


def test_runner_dry_run_with_proposals(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()
    (repo_root / "AGENTS.md").write_text("# AGENTS\n\n- Existing rule\n", encoding="utf-8")

    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    run_dir = _make_run_summary(logs_root, "run_prop", "2025-06-15", start_time=now - timedelta(hours=1))
    transcript = run_dir / "agent-transcript.jsonl"
    transcript.write_text(
        json.dumps({"content": "Learning: should always validate input before processing"}) + "\n",
        encoding="utf-8",
    )

    runner = CompoundReviewRunner(repo_root=repo_root, logs_repo_root=logs_root)
    result = runner.run(run_id="run_dry", since=now - timedelta(hours=24), dry_run=True)
    assert result.learnings_count >= 1
    assert result.updates_written == []
    assert result.pr_result is None


def test_runner_saves_cursor_after_scan(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()

    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    _make_run_summary(logs_root, "run_cur", "2025-06-15", start_time=now - timedelta(hours=1))

    runner = CompoundReviewRunner(repo_root=repo_root, logs_repo_root=logs_root)
    runner.run(run_id="run_cursor_test", since=now - timedelta(hours=24), dry_run=True)

    cursor = load_scan_cursor(logs_root, str(repo_root.resolve()))
    assert cursor is not None
    assert cursor.last_run_id == "run_cur"


def test_runner_uses_cursor_for_cutoff(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    logs_root = tmp_path / "logs"
    repo_root.mkdir()
    logs_root.mkdir()

    now = datetime(2025, 6, 15, 3, 0, 0, tzinfo=UTC)
    # Old run that a 24h window would miss
    _make_run_summary(logs_root, "run_old", "2025-06-13", start_time=now - timedelta(hours=50))
    # Set cursor to before the old run
    save_scan_cursor(
        logs_root,
        str(repo_root.resolve()),
        ScanCursor(last_scan=now - timedelta(hours=72), last_run_id=""),
    )

    runner = CompoundReviewRunner(repo_root=repo_root, logs_repo_root=logs_root)
    result = runner.run(run_id="run_cursor_scan", dry_run=True)
    # Cursor predates the old run, so it should be included
    assert "run_old" in result.runs_scanned
