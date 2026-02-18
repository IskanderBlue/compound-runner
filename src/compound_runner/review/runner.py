"""Top-level compound review runner."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from compound_runner.contradiction_checker.checker import ContradictionChecker, ContradictionReport

from .extract import ExtractionResult, InstructionProposal, external_extract, heuristic_extract
from .logs_scan import ScanCursor, load_scan_cursor, save_scan_cursor, scan_recent_runs
from .pr import PRResult, build_pr_body, commit_and_push, create_branch, open_draft_pr
from .update_instructions import ClassifiedProposal, UpdateResult, stage_proposals


def _empty_result() -> ReviewResult:
    return ReviewResult(
        runs_scanned=[],
        learnings_count=0,
        proposals_count=0,
        safe_count=0,
        conflict_count=0,
        updates_written=[],
        pr_result=None,
        contradiction_report=None,
    )


@dataclass(frozen=True, slots=True)
class ReviewResult:
    runs_scanned: list[str]
    learnings_count: int
    proposals_count: int
    safe_count: int
    conflict_count: int
    updates_written: list[UpdateResult]
    pr_result: PRResult | None
    contradiction_report: ContradictionReport | None

    def as_dict(self) -> dict[str, object]:
        return {
            "runs_scanned": self.runs_scanned,
            "learnings_count": self.learnings_count,
            "proposals_count": self.proposals_count,
            "safe_count": self.safe_count,
            "conflict_count": self.conflict_count,
            "updates_written": [
                {
                    "target_file": u.target_file,
                    "rules_written": u.rules_written,
                    "rules_skipped": u.rules_skipped,
                }
                for u in self.updates_written
            ],
            "pr_result": {
                "branch": self.pr_result.branch,
                "pr_url": self.pr_result.pr_url,
                "outcome": self.pr_result.outcome,
            }
            if self.pr_result
            else None,
        }


class CompoundReviewRunner:
    """Orchestrate the full compound review: scan → extract → check → stage → PR.

    All proposals are staged into instruction files for the PR diff.
    None are applied independently — the human reviewer decides what to merge.
    """

    def __init__(self, repo_root: Path, logs_repo_root: Path):
        self.repo_root = repo_root.resolve()
        self.logs_repo_root = logs_repo_root.resolve()

    def _repo_key(self) -> str:
        return str(self.repo_root)

    def _load_existing_instructions(self) -> list[tuple[str, str]]:
        existing: list[tuple[str, str]] = []
        for name in ("AGENTS.md", "CLAUDE.md"):
            path = self.repo_root / name
            if path.exists():
                existing.append((name, path.read_text(encoding="utf-8")))
        return existing

    def _build_proposed_text(self, proposals: list[InstructionProposal]) -> str:
        lines: list[str] = []
        for proposal in proposals:
            lines.append(f"- {proposal.proposed_rule}")
        return "\n".join(lines)

    def _classify_proposals(
        self,
        proposals: list[InstructionProposal],
        report: ContradictionReport,
    ) -> list[ClassifiedProposal]:
        """Pair each proposal with its contradiction-checker classification."""
        conflict_rules = {
            finding.proposed_rule
            for finding in report.findings
            if finding.classification == "needs_human_review"
        }
        classified: list[ClassifiedProposal] = []
        for proposal in proposals:
            classification = (
                "needs_human_review"
                if proposal.proposed_rule in conflict_rules
                else "safe_to_apply"
            )
            classified.append(ClassifiedProposal(proposal=proposal, classification=classification))
        return classified

    def run(
        self,
        *,
        run_id: str,
        since: datetime | None = None,
        since_hours: int = 24,
        extractor_cmd: str | None = None,
        dry_run: bool = False,
    ) -> ReviewResult:
        # 1. Determine scan cutoff: explicit `since` > cursor > since_hours fallback
        scan_cutoff = since
        if scan_cutoff is None:
            cursor = load_scan_cursor(self.logs_repo_root, self._repo_key())
            if cursor is not None:
                scan_cutoff = cursor.last_scan

        runs = scan_recent_runs(
            self.logs_repo_root, since=scan_cutoff, since_hours=since_hours
        )
        if not runs:
            return _empty_result()

        # 2. Extract learnings and proposals
        if extractor_cmd:
            extraction = external_extract(runs, extractor_cmd)
        else:
            extraction = heuristic_extract(runs)

        if not extraction.proposals:
            # Still save cursor even if no proposals — the runs were scanned.
            now = datetime.now(UTC)
            save_scan_cursor(
                self.logs_repo_root,
                self._repo_key(),
                ScanCursor(last_scan=now, last_run_id=runs[0].run_id),
            )
            return ReviewResult(
                runs_scanned=extraction.runs_scanned,
                learnings_count=len(extraction.learnings),
                proposals_count=0,
                safe_count=0,
                conflict_count=0,
                updates_written=[],
                pr_result=None,
                contradiction_report=None,
            )

        # 3. Run contradiction checker
        existing = self._load_existing_instructions()
        proposed_text = self._build_proposed_text(extraction.proposals)
        checker = ContradictionChecker()
        report = checker.check(existing_texts=existing, proposed_text=proposed_text)

        safe_count = sum(1 for f in report.findings if f.classification == "safe_to_apply")
        conflict_count = sum(1 for f in report.findings if f.classification == "needs_human_review")

        # 4. Classify all proposals
        classified = self._classify_proposals(extraction.proposals, report)

        if dry_run:
            now = datetime.now(UTC)
            save_scan_cursor(
                self.logs_repo_root,
                self._repo_key(),
                ScanCursor(last_scan=now, last_run_id=runs[0].run_id),
            )
            return ReviewResult(
                runs_scanned=extraction.runs_scanned,
                learnings_count=len(extraction.learnings),
                proposals_count=len(extraction.proposals),
                safe_count=safe_count,
                conflict_count=conflict_count,
                updates_written=[],
                pr_result=None,
                contradiction_report=report,
            )

        # 5. Stage ALL proposals into instruction files for the PR diff
        updates = stage_proposals(self.repo_root, classified, run_id)

        # 6. Create branch, commit, push, open draft PR
        repo_str = str(self.repo_root)
        branch = create_branch(repo_str, run_id)
        commit_and_push(repo_str, branch, run_id)

        pr_body = build_pr_body(
            run_id=run_id,
            runs_scanned=extraction.runs_scanned,
            safe_count=safe_count,
            conflict_count=conflict_count,
            contradiction_report=report,
        )
        pr_result = open_draft_pr(repo_str, branch, pr_body, run_id)

        # 7. Save scan cursor after successful run
        now = datetime.now(UTC)
        save_scan_cursor(
            self.logs_repo_root,
            self._repo_key(),
            ScanCursor(last_scan=now, last_run_id=runs[0].run_id),
        )

        return ReviewResult(
            runs_scanned=extraction.runs_scanned,
            learnings_count=len(extraction.learnings),
            proposals_count=len(extraction.proposals),
            safe_count=safe_count,
            conflict_count=conflict_count,
            updates_written=updates,
            pr_result=pr_result,
            contradiction_report=report,
        )

    @staticmethod
    def write_summary(summary_path: Path, result: ReviewResult) -> None:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(
            json.dumps(result.as_dict(), indent=2), encoding="utf-8"
        )
