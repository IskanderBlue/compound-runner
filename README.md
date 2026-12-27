# Compound Runner

Agent-agnostic unattended automation runner with safety guardrails.

## Style Guide
- See `docs/STYLE_GUIDE.md` for coding, testing, script, and commit conventions.

## Initial Scope
- safe-runner policy enforcement (argv-first command checks)
- quality gate orchestration
- adapter layer for Codex/Amp/Claude Code
- split-repo observability model (public code repo + private logs repo)

## Test Runner
- PowerShell: `.\scripts\test.ps1`

## Quality Gates
- Config lives at `config/quality-gates.json` with:
  - `gates`: list of `{ "name", "command", "required" }`
  - `limits`: execution caps (`max_files_changed`, `max_loc_delta`, `max_new_files`, `max_single_file_loc_change`)
- Run via wrapper:
  - `python .\scripts\compound\quality-gates --config .\config\quality-gates.json --summary-path C:\path\to\logs-repo\logs\compound\YYYY-MM-DD\gate-results.json`
  - Or with private logs repo pathing + `run_id` propagation:
  - `python .\scripts\compound\quality-gates --config .\config\quality-gates.json --logs-repo-root C:\path\to\private-logs-repo --run-id run_20260214T050000Z_ab12cd34`
- Exit code:
  - `0` when all required gates pass and all limits pass
  - `2` when any required gate fails or any limit is exceeded
- `gate-results.json` is machine-readable and includes gate outcomes, diff metrics, limit failures, and `pr_allowed`.

## Contradiction Checker
- Compare proposed instruction updates against current instruction files:
  - `python .\scripts\compound\contradiction-check --existing .\AGENTS.md .\CLAUDE.md --proposed .\tasks\proposed-instruction-updates.md --report-path C:\path\to\logs-repo\logs\compound\YYYY-MM-DD\contradiction-report.json`
  - Or with private logs repo pathing + `run_id` propagation:
  - `python .\scripts\compound\contradiction-check --existing .\AGENTS.md .\CLAUDE.md --proposed .\tasks\proposed-instruction-updates.md --logs-repo-root C:\path\to\private-logs-repo --run-id run_20260214T050000Z_ab12cd34`
- Output classifications per proposed rule:
  - `safe_to_apply`
  - `needs_human_review` (includes existing rule reference, conflict rationale, and suggested merged wording)
- Exit code:
  - `0` when no conflicts are detected
  - `2` when one or more proposals need human review

## PR Metadata Bridge
- Generate a minimal, non-sensitive public PR body from run metadata:
  - `python .\scripts\compound\build-pr-metadata --run-id run_20260214T050000Z_ab12cd34 --gate-results C:\path\to\private-logs-repo\logs\compound\YYYY-MM-DD\run_20260214T050000Z_ab12cd34\gate-results.json --repo-url https://github.com/org/repo --commit-sha <sha1> --commit-sha <sha2> --output .\tmp\pr-body.md`
- Output includes only:
  - `run_id`
  - gate summary pass/fail fields
  - commit SHA links
- Output excludes raw logs/transcripts/artifacts by design.

## Logs Retention
- Prune verbose artifacts older than 30 days in private logs repo:
  - `python .\scripts\compound\logs-maintenance cleanup --logs-repo-root C:\path\to\private-logs-repo --keep-days 30`
- Append compact non-sensitive run history:
  - `python .\scripts\compound\logs-maintenance append-history --logs-repo-root C:\path\to\private-logs-repo --entry-json .\tmp\history-entry.json`

## Secret Screening
- Persisted artifact writes pass through redaction for known secret formats, key-name patterns, auth headers, env-dump commands, and high-entropy token candidates.
- `run-summary.json` includes:
  - `secrets_redacted.count`
  - `secrets_redacted.categories`
- Redaction is in-place and non-blocking (run continues).

## Alerting
- Publish event comments to a standing GitHub issue:
  - `python .\scripts\compound\notify-nightly --event gate_failed --run-id run_20260214T050000Z_ab12cd34 --details-json .\tmp\alert-details.json --repo owner/repo --issue-number 123 --dry-run`
- Event types:
  - `draft_pr_opened`, `gate_failed`, `hard_block_triggered`, `limit_exceeded`, `run_error`, `secrets_redacted`, `clean_no_pr`
- `clean_no_pr` is silent (no comment). All other events render one comment and include `run_id`.
- Alert payload text is passed through redaction before publishing.

## Nightly Orchestration
- Run sequential nightly flow (`task_step` then `review_step`) from config:
  - `python .\scripts\compound\nightly-orchestrate --config .\config\nightly-orchestration.json --logs-repo-root C:\path\to\private-logs-repo`
- Apply rollout phase behavior via config only:
  - `python .\scripts\compound\nightly-orchestrate --config .\config\nightly-orchestration.json --logs-repo-root C:\path\to\private-logs-repo --phase-config .\config\phase-gates.json --phase phase0`
- Run summary is written to:
  - `logs/compound/YYYY-MM-DD/<run_id>/run-summary.json` in the private logs repo.
- Outcome states include:
  - `dry_run`, `pr_opened`, `gate_failed`, `limit_exceeded`, `policy_blocked`, `agent_error`, `timeout`
- `phase0` blocks writes by skipping step execution (`dry_run` outcome); `phase2+` allows normal draft-PR flow behavior.

## Safe-Runner Enforced Codex Launch
- Start Codex through launcher: `.\scripts\compound\start-codex.ps1`
- This prepends `scripts/compound/shims` on `PATH` so `git`/`gh`/`pip`/`python`/`py` route through `safe-runner`.
- Task soft-block preapprovals are loaded from `tasks/current-task.md`.
- Optional branch automation: add `run_branch: automation/<name>` (or `branch:`) in `tasks/current-task.md`; launcher will switch/create that branch before starting Codex.

## Blocked Commands
### Hard-blocked
- `git push ... main` and refspec variants that target `main` (`:main`, `HEAD:main`, `*:main`)
- `git push --force`
- `git push --force-with-lease`
- `git reset --hard`
- `git clean -fd` / `git clean -fdx`
- `gh pr merge ...`
- `gh api repos/*/pulls/*/merge`
- `gh api graphql` merge mutations (`mergePullRequest`, `enablePullRequestAutoMerge`)
- `git branch -D main`
- `rm -r /`, `rm -r ~`, `rm -r ${HOME}`, `rm -r .` (with or without `-f`), and the contents of a root, a home or the current folder (`/*`, `~/*`, `*`)
- `curl ... | bash` / `curl ... | sh`
- `rm -r` or `find -delete` in `.tmp` that does not name its target: `.tmp`, `.tmp/*`, `.tmp/<name>_*`, or an absolute path. The message gives the agent the correct form, so no person has to answer. The policy permits `rm -r .tmp/<folder>` and `rm -r .tmp/<folder>/*`.
- recursive permission broadening (`chmod -R ...`, `icacls ... /grant *:F`)
- SQL destructive patterns containing `DROP DATABASE` or `DROP SCHEMA`

### Soft-blocked (require explicit task preapproval in `allowed_commands`)
- `pip install ...`
- `pip uninstall ...`
- `python -m pip install ...`
- `python -m pip uninstall ...`
- `python manage.py makemigrations ...`
- `rm -r <non-ephemeral-path>` (with or without `-f`), also behind a prefix (`sudo`, `xargs`), in a group, or in a nested shell
- `find <non-ephemeral-path>` with `-delete` or `-exec rm`
- `python -c` with `rmtree`
- `git stash drop`
- `git branch -D <non-main-branch>`
- `git push` that does not name each branch (no branch, `HEAD`, a variable, `--all`, `--mirror`, or `--tags` with no branch)


### tail the terminal where run-task.ps1 is running

Launch with Tee-Object so output goes to both screen and file:

`..\compound-runner\scripts\compound\run-task.ps1 -Agent claude -AgentArgs '-p "..." --dangerously-skip-permissions' 2>&1 | Tee-Object -FilePath .\task-output.log`
`..\compound-runner\scripts\compound\run-task.ps1 -Agent codex -AgentArgs '"Your prompt here"' 2>&1 | Tee-Object -FilePath .\task-output.log`

Then from another window:

`Get-Content .\task-output.log -Wait`
