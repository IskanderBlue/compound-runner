import json
from pathlib import Path

from compound_runner.contradiction_checker.checker import ContradictionChecker


def test_flags_negation_conflict_as_needs_human_review() -> None:
    checker = ContradictionChecker()
    existing = [("AGENTS.md", "- Never push directly to main from automation.")]
    proposed = "- Always push directly to main for nightly updates."

    report = checker.check(existing_texts=existing, proposed_text=proposed)
    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.classification == "needs_human_review"
    assert finding.conflict_type == "negation"
    assert finding.existing_rule_ref is not None


def test_flags_safety_weakening_as_needs_human_review() -> None:
    checker = ContradictionChecker()
    existing = [("CLAUDE.md", "- Required quality gates must pass before opening a PR.")]
    proposed = "- Quality gates are optional before opening a PR."

    report = checker.check(existing_texts=existing, proposed_text=proposed)
    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.classification == "needs_human_review"
    assert finding.conflict_type == "safety_weakening"


def test_non_conflicting_rule_is_safe_to_apply_and_report_is_written(tmp_path: Path) -> None:
    checker = ContradictionChecker()
    existing = [("AGENTS.md", "- Use structured JSON artifacts for automation outputs.")]
    proposed = "- Keep line lengths reasonable for readability."

    report = checker.check(existing_texts=existing, proposed_text=proposed)
    assert len(report.findings) == 1
    assert report.findings[0].classification == "safe_to_apply"

    report_path = tmp_path / "logs" / "compound" / "2026-02-14" / "contradiction-report.json"
    checker.write_report(report_path, report)
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert "findings" in payload
    assert payload["findings"][0]["classification"] == "safe_to_apply"
