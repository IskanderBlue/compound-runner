# Safe Compound Automation Plan (Risk-First)

## Goal
Run a nightly compound loop that can execute broadly across the repo while preventing destructive actions, low-quality merges, and contradictory long-term guidance.

Scope: This policy is for unattended automation only. If attended mode is added later, define a separate policy file and controls.

Portability: This plan is repo-agnostic. The risk model, denylist hard-blocks, execution limits, observability, and nightly sequence apply to any codebase. Repo-specific values (quality gate commands, soft-block patterns, safe temp dirs) are concentrated in the Quality Gates and Soft-block sections — adopting repos substitute their own toolchain there. Examples in this document use Python/Django tooling as concrete illustrations.

## Non-Negotiable Safety Invariants
- Never push directly to `main` from automation.
- Never run hyperdestructive commands in unattended mode.
- Never open a PR if required quality gates fail.
- Never auto-apply contradictory AGENTS/CLAUDE guidance without human review.

## Risk Model

### R1. Data/worktree destruction
Primary failure mode: unattended command wipes local or remote state.

Controls:
- Command denylist in wrapper/runner.
- Protected branches (`main` requires PR).
- Bot account cannot force-push protected branches.
- Job runs in clean disposable workspace where possible.

### R2. Bad code shipped overnight
Primary failure mode: agent opens PR that fails quality or introduces regressions.

Controls:
- Mandatory pre-PR gates: lint + tests + optional security scan.
- Iteration/time/change-size limits.
- Draft PR only.
- CI-required checks before merge.

### R3. Prompt/instruction drift
Primary failure mode: AGENTS/CLAUDE files accumulate noise or conflicting rules.

Controls:
- Contradiction detector for instruction updates.
- Route conflicts into `needs-human-review` section or separate PR note.
- Require explicit human ack before conflict rules become active.

### R4. Permission overreach/secrets leakage
Primary failure mode: unattended run has unnecessary credentials or access.

Controls:
- Least-privilege bot token.
- No production credentials in nightly environment.
- Scoped env files per job role.
- Log redaction for tokens/secrets.

## Permission Strategy (Broad but Non-Destructive)

Allow by default:
- Repo read/write.
- Branch create/push (non-main).
- Local command execution needed for build/test.
- `gh pr create --draft`.

### Explicit Denylist

The `safe-runner` wrapper rejects any command matching these patterns before execution. No override flag exists for the **hard-block** tier in unattended mode.

#### Hard-block (never in unattended scripts)

> **Notation:** `<any-remote>` and `<any-ref>` in the table below are wildcard placeholders — the argv parser should match any token in that position, not the literal strings.

| Pattern | Reason |
|---------|--------|
| `git push origin main` | Direct push to main bypasses PR review |
| `git push <any-remote> <any-ref>:main` | Refspec push can still update main |
| `git push <any-remote> HEAD:main` | Alternate refspec for direct main update |
| `git push <any-remote> refs/heads/*:main` | Explicit ref path to main |
| `git push <any-remote> :main` | Deletes remote main branch |
| `git push --force`, `git push -f`, `git push --force-with-lease`, `git push <any-remote> +<any-ref>` | Force-push can destroy remote history |
| `git reset --hard` | Destroys uncommitted work |
| `git clean -fd`, `git clean -fdx` | Deletes untracked/ignored files irreversibly |
| `gh pr merge` | Merging is a human decision |
| `gh api repos/*/pulls/*/merge` | API path to merge PRs outside `gh pr merge` |
| `gh api graphql` with merge mutations | GraphQL path to merge PRs outside REST/CLI merge commands. **Requires query-body inspection** — argv parsing alone is insufficient; `safe-runner` must scan the GraphQL query string for `mergePullRequest` and `enablePullRequestAutoMerge` mutation names. |
| `git branch -D main` | Destructive local branch deletion of primary branch |
| `rm -r /`, `rm -r ~`, `rm -r ${HOME}`, `rm -r .` (with or without `-f`), and the contents of a root or a home folder (`/*`, `~/*`) | Catastrophic recursive delete |
| `DROP DATABASE`, `DROP SCHEMA` (non-ephemeral) | Production data destruction |
| `curl ... \| bash`, `curl ... \| sh` | Remote code execution |
| `chmod -R`, `icacls ... /grant *:F` | Broad permission changes |

#### Soft-block (blocked unless task explicitly requires it)

| Pattern | When allowed |
|---------|--------------|
| `pip install`, `pip uninstall` | Only when task involves dependency changes |
| `python manage.py makemigrations` | Only when task explicitly requests schema changes |
| `rm -r <path>`, with or without `-f` (outside `.tmp/`, `__pycache__/`, `.pytest_cache/`) | Only with explicit temp-dir allowlist match |
| `find <path>` with `-delete` or `-exec rm` (outside the same folders) | Only with explicit temp-dir allowlist match |
| `python -c` with `rmtree` | Only when the task names the command. The policy does not read the path. |
| `Remove-Item -Recurse <path>` in PowerShell (outside the same folders) | Only with explicit temp-dir allowlist match |
| `git stash` (not `list` or `show`), `git branch -D` | Only for cleanup of automation's own branches |
| `git checkout`, `git checkout-index`, `git switch`, `git restore`, `git clean`, `git rebase`, `git merge`, `git cherry-pick`, `git revert` | Only when the task names the command |
| `git push` that does not name each branch (no branch, `HEAD`, a variable, `--all`, `--mirror`, or `--tags` with no branch) | Only when the task names the command. This push can go to `main`. A push that names a branch other than `main` passes. |
| `git show`, `git cat-file` | Only when the task names the command. The output can replace a file that has uncommitted work. |

#### Implementation

Route all automation commands through `scripts/compound/safe-runner`:
- Parse commands as argv first (tokenized command + args) and enforce policy on parsed structure.
- Use regex fallback only when the command is shell-wrapped and argv parsing is not possible.
- Match against denylist before execution (regex is anchored, not naive substring — avoid false positives on e.g. `grep "git push --force"`).
- Log all blocked attempts with the full command and reason.
- Hard-blocks exit the run immediately.
- Soft-blocks require preemptive per-task approval from the task definition `.md`. If not preapproved, exit the run (fail-closed).
- Approval source of truth: a fenced `code` block named `allowed_commands` in the task `.md`, authored/reviewed by a human.
- `allowed_commands` entries must be explicit command templates (argv form), not broad globs (e.g., allow `python manage.py makemigrations core`, not `python manage.py *`).
- `safe-runner` must treat the task `.md` as read-only input and refuse runtime self-modification of `allowed_commands`.

## Execution Limits

Concrete caps per nightly task run. Phase 2 starts tight; Phase 3 loosens after reliability data supports it.

| Limit | Phase 2 | Phase 3 | Notes |
|-------|---------|---------|-------|
| Wall-clock timeout | 45 min | 90 min | Kill the agent process after this |
| Compound loop iterations | 15 | 30 | One iteration = one agent turn (tool call + response) |
| Max files changed | 30 | 50 | Counted at PR-creation time via `git diff --stat` |
| Max LOC delta (added + removed) | 800 | 1500 | Prevents runaway refactors |
| Max new files created | 10 | 20 | Catches accidental scaffolding sprawl |
| Max single-file LOC change | 300 | 500 | Forces incremental changes |

**Enforcement:**
- Timeout: the scheduler wraps the agent process; hard-kill on expiry.
- Iteration count: tracked inside the compound loop; exit cleanly when hit.
- File/LOC limits: checked by `quality-gates` before PR creation. If exceeded, the PR is not opened and the run is logged as "limit-exceeded".

## Quality Gates (Hard)

PR creation requires all pass:
- `ruff check .`
- `pytest`
- Execution limits (above) not exceeded.
- Optional: `bandit -r .` and `pip-audit` (start advisory, then enforce)
- No migration creation unless explicitly requested by task.

Failure behavior:
- Stop execution.
- Persist logs/artifacts.
- Open/update a "failed nightly run" issue/comment instead of PR.

## Contradiction Review Workflow

### Detection
When nightly review proposes instruction changes:
- Compare new rules against existing `AGENTS.md` and `CLAUDE.md`.
- Flag when a new rule:
  - Negates an existing directive.
  - Weakens safety/quality requirements.
  - Uses absolute language without scope (e.g., "always"/"never") conflicting with current policy.

### Triage output
Write one of:
- `safe_to_apply`
- `needs_human_review`

For `needs_human_review`, include:
- Existing rule reference
- Proposed rule
- Why conflict exists
- Suggested merged wording

Triage output is included in the instruction update draft PR body (Step 2 of Nightly Sequence) for human review.

## Nightly Sequence

Task-first, review-second. Human approves/denies during the day; approved learnings feed the next night's task.

### Step 1 - Auto-Compound Task
- Pull latest `main` (which already includes any human-approved instruction updates from yesterday's review).
- Select top priority item.
- Generate PRD/tasks.
- Execute loop with safe runner.
- Run quality gates.
- Open draft PR only on pass; log failure otherwise.

### Step 2 - Compound Review
- Load per-repo scan cursor (`.last-scan.json`) to determine which runs to analyze. Falls back to last 24h if no cursor exists. Optional `--since` CLI flag overrides both.
- Collect explicit learnings written by agents during the task step (`explicit-learnings.jsonl` in run artifact directories), plus heuristic extraction from transcripts and command logs.
- Run contradiction detector on all proposals.
- Classify all updates as `safe_to_apply` or `needs_human_review`.
- Stage **all** proposals into instruction files (annotated with their classification) and open a separate draft PR. No rules are applied independently — the human reviewer decides what to merge.
- Save updated scan cursor after processing.

### Daytime - Human Review
- Review task PR: approve, request changes, or close.
- Review instruction PR: approve safe updates, resolve flagged conflicts.
- Approved instruction changes merge into `main` before the next nightly run.

## Rollout Plan

### Phase 0 - Dry Run (No Writes)
- Execute full logic with write operations disabled.
- Produce logs showing what would be changed.
- Exit criteria: 5 consecutive clean dry runs.

### Phase 1 - Write Docs, No Code PRs
- Permit AGENTS/CLAUDE updates (safe-only) via draft PR.
- No feature implementation.
- Exit criteria: contradiction triage is stable and low-noise.

### Phase 2 - Code PRs with Tight Limits
- Enable task execution with strict max iteration/file/LOC limits.
- Require all quality gates.
- Draft PR only.

### Phase 3 - Broader Autonomy
- Expand limits gradually after reliability metrics hold.
- Keep destructive denylist and branch protection permanent.

## Observability & Audit

### Repo Separation

Use separate repositories for code and logs:
- Public code repo: source code and PRs only.
- Private logs repo: automation logs/artifacts only.

Rules:
- Never commit logs/artifacts to the public code repo.
- Every run gets a `run_id` that is written to both repos for traceability.
- Public PR body includes only minimal metadata (`run_id`, gate summary, commit SHA links), never raw logs.

### Storage

All run artifacts go to the private logs repo path `logs/compound/YYYY-MM-DD/`. Each run produces:

| File | Contents |
|------|----------|
| `run-summary.json` | `run_id`, task selected, start/end time, iteration count, outcome (`pr_opened` / `gate_failed` / `limit_exceeded` / `error`), PR URL if opened |
| `commands.log` | Every command executed by `safe-runner`, with timestamps, exit codes, and any denylist rejections |
| `agent-transcript.jsonl` | Full agent conversation (prompt + responses), one JSON object per turn |
| `explicit-learnings.jsonl` | Learnings explicitly written by agents during the run via `compound-learnings add`. Schema: `{text, target_file, timestamp, source, run_id}` |
| `gate-results.json` | Lint/test/security output and pass/fail per gate |
| `contradiction-report.json` | Proposed instruction changes with `safe_to_apply` / `needs_human_review` classification and reasoning |
| `review-summary.json` | Compound review output: runs scanned, proposals extracted, classifications, PR result |
| `diff.patch` | `git diff` of all changes at PR-creation time (or at failure time) |

Additionally, the logs repo maintains:
- `.last-scan.json` at `logs/compound/.last-scan.json` — per-repo scan cursor tracking which runs have been processed by the review step. Schema: `{repos: {<repo_path>: {last_scan: ISO datetime, last_run_id: string}}}`. The `--since` CLI flag overrides the stored cursor.

### Log Secret Screening

Before persisting logs/artifacts, run a redaction pipeline:
- Prefer structured logging fields (`argv_program`, `argv_args`, `exit_code`, `duration_ms`) rather than raw shell strings where possible.
- Pattern-based masking for known secret formats (`ghp_`, `github_pat_`, `sk-`, `AKIA`, private key headers, JWT-like tokens, DSNs, passwords in URLs).
- Entropy-based detector for high-entropy strings (candidate secrets not matched by known patterns).
- Key-name detector for common sensitive keys (`api_key`, `token`, `secret`, `password`, `authorization`, `cookie`).
- Command/output scrubber for env dumps (`env`, `set`, `printenv`) and auth headers.

Policy:
- Store only redacted logs in `logs/compound/`.
- If secrets are detected, redact in place and continue the run. Log the detection category and count in `run-summary.json` under a `secrets_redacted` field for audit.
- Keep raw unredacted stdout/stderr out of persistent storage.

### Alerting

Notification via GitHub Issue comment on the repo's standing "Nightly Automation" issue:

| Event | Action |
|-------|--------|
| Draft PR opened | Comment with PR link + one-line summary |
| Quality gate failed | Comment with which gate failed + snippet from gate output |
| Denylist hard-block triggered | Comment with blocked command (redacted if contains secrets) |
| Limit exceeded | Comment with which limit was hit and the value |
| Run errored/crashed | Comment with error type + last 20 lines of `commands.log` |
| Secrets redacted during run | Comment with count and detection categories (e.g. "2 secrets redacted: GitHub PAT, JWT"). Run continued normally. |
| Clean run, no PR needed | No notification (silent success) |

### Retention

- Keep 30 days of verbose artifacts in the private logs repo (`commands.log`, `agent-transcript.jsonl`, `explicit-learnings.jsonl`, `gate-results.json`, `diff.patch`, `contradiction-report.json`, `review-summary.json`).
- Older verbose artifacts are auto-deleted by a cleanup step at the start of each nightly run.
- Keep a permanent compact history in the private logs repo `logs/compound/history.jsonl` (append-only). Schema is minimal and non-sensitive: `{run_id, task, start_time, end_time, iterations, outcome, pr_url, secrets_redacted, gate_results_summary}`.
- Stale automation branches (no open PR) are cleaned up manually during daytime review.

## Immediate Next Actions
1. Implement `safe-runner` command wrapper with denylist enforcement.
2. Add `scripts/compound/quality-gates` to run lint/tests/security checks.
3. Add contradiction checker for `AGENTS.md`/`CLAUDE.md` updates.
4. Wire jobs in scheduler: task step → review step (sequential, not fixed-time).
5. Run Phase 0 dry runs and review outputs before enabling writes.

## Piecewise Implementation Backlog

### WP1 - Policy Spec Freeze
- Scope: Finalize this `.md` as source-of-truth policy for unattended automation.
- Deliverables:
  - Confirm denylist, soft-block policy, retention policy, and repo-separation policy.
  - Add version tag/date at top of this file.
- Acceptance criteria:
  - Human-approved policy version committed.
  - No unresolved TODO markers in policy sections.

### WP2 - Task File Contract (`allowed_commands`)
- Scope: Define exact format for task `.md` approval block.
- Deliverables:
  - Parser spec for fenced `code` block named `allowed_commands`.
  - Two examples: one valid, one invalid.
- Acceptance criteria:
  - Invalid formats fail parsing.
  - Only explicit argv templates are accepted.

### WP3 - `safe-runner` Classifier (Read-Only)
- Scope: Build argv-first parser + policy classifier without command execution.
- Deliverables:
  - Classifications: `allowed`, `soft_block`, `hard_block`.
  - Regex fallback path for shell-wrapped commands.
- Acceptance criteria:
  - Correctly blocks: `git push <remote> <ref>:main`, `gh pr merge`, `gh api graphql` merge mutation.
  - Logs include reason codes per decision.

### WP4 - `safe-runner` Execution Mode
- Scope: Enable real command execution for `allowed`; fail-closed for blocked commands.
- Deliverables:
  - Execution pipeline with structured event logging.
  - Non-zero exit on block.
- Acceptance criteria:
  - Hard-block terminates run immediately.
  - Soft-block without preapproval terminates run.

### WP5 - Soft-Block Preapproval Enforcement
- Scope: Enforce per-task `allowed_commands` source-of-truth.
- Deliverables:
  - Loader for task `.md` allowlist.
  - Exact argv template matcher.
  - Protection against runtime self-modification.
- Acceptance criteria:
  - Soft-block command runs only when explicitly listed.
  - Any attempt to modify `allowed_commands` during run is rejected.

### WP6 - Quality Gates
- Scope: Implement configurable `quality-gates` runner. Gate commands are repo-specific (e.g., `ruff check .` + `pytest` for Python/Django repos); the runner accepts a list of gate definitions from config.
- Deliverables:
  - Configurable gate runner (list of `{ name, command, required }` entries)
  - Execution limit checks (files/LOC/single-file/new-files)
  - Machine-readable gate summary artifact
- Acceptance criteria:
  - Any failed required gate prevents PR creation.
  - Gate summary is written to logs repo.
  - Adding/removing gates requires only config changes, not code changes.

### WP7 - Contradiction Checker
- Scope: Detect and classify instruction-update conflicts.
- Deliverables:
  - `safe_to_apply` / `needs_human_review` output
  - rationale payload for each finding
- Acceptance criteria:
  - Report generated for each review run.
  - Report attached/summarized in instruction-update draft PR.

### WP8 - Private Logs Repo Integration
- Scope: Send all artifacts to private logs repo only.
- Deliverables:
  - `run_id` generation and propagation.
  - Artifact pathing under `logs/compound/YYYY-MM-DD/` in logs repo.
- Acceptance criteria:
  - No logs/transcripts/artifacts written to public code repo.
  - Public PR references `run_id` only.

### WP9 - PR Metadata Bridge (Public Repo)
- Scope: Publish minimal, non-sensitive run metadata to public PRs.
- Deliverables:
  - PR body template with `run_id`, gate summary, commit SHA links.
- Acceptance criteria:
  - No raw transcript/log payload in PR body/comments.

### WP10 - Retention & Cleanup
- Scope: Enforce retention policy in logs repo.
- Deliverables:
  - 30-day verbose artifact pruning.
  - Permanent append-only `history.jsonl` with minimal schema.
- Acceptance criteria:
  - Cleanup runs automatically at nightly start.
  - `history.jsonl` remains non-sensitive and compact.

### WP11 - Nightly Orchestration
- Scope: Wire sequential nightly flow: Task step -> Review step.
- Deliverables:
  - Scheduler definitions.
  - timeout handling and run outcome states.
- Acceptance criteria:
  - End-to-end dry run completes with expected state transitions.

### WP12 - Phase Gates (0-3)
- Scope: Make rollout phase a config toggle, not a code rewrite.
- Deliverables:
  - Config flags for write mode, PR mode, and enforcement strictness.
- Acceptance criteria:
  - Promotion between phases requires config change only.
  - Phase 0 blocks writes; Phase 2+ allows draft PR flow.

### WP13 - Log Secret Screening
- Scope: Build redaction pipeline that runs before persisting any log artifacts.
- Deliverables:
  - Pattern-based masking for known secret formats (`ghp_`, `github_pat_`, `sk-`, `AKIA`, private key headers, JWT-like tokens, DSNs, passwords in URLs).
  - Entropy-based detector for high-entropy strings not matched by known patterns.
  - Key-name detector for common sensitive keys (`api_key`, `token`, `secret`, `password`, `authorization`, `cookie`).
  - Command/output scrubber for env dumps (`env`, `set`, `printenv`) and auth headers.
  - `secrets_redacted` field in `run-summary.json` with count and categories.
- Acceptance criteria:
  - No unredacted secrets reach persistent storage.
  - Redaction does not halt the run — redact in place and continue.
  - False-positive rate is tolerable (reviewed during Phase 0 dry runs).

### WP14 - Alerting (GitHub Issue Comments)
- Scope: Implement notification system via comments on a standing "Nightly Automation" GitHub Issue.
- Deliverables:
  - Comment templates for each event type (draft PR opened, gate failed, hard-block triggered, limit exceeded, run error, secrets redacted).
  - Silent-success policy (no comment when run is clean and no PR needed).
  - Redaction of sensitive content in alert payloads.
- Acceptance criteria:
  - Every non-silent event produces exactly one issue comment.
  - Alert comments never contain raw secrets or full log dumps.
  - Comment includes `run_id` for cross-referencing with logs repo.

### WP Dependencies

```
WP1 (policy freeze)
 └→ WP2 (task file contract)
     └→ WP3 (safe-runner classifier)
         └→ WP4 (safe-runner execution)
         └→ WP5 (soft-block preapproval) — also depends on WP2
 └→ WP6 (quality gates)
 └→ WP7 (contradiction checker)

WP8 (logs repo integration)
 └→ WP9 (PR metadata bridge)
 └→ WP10 (retention & cleanup)
 └→ WP13 (secret screening)
 └→ WP14 (alerting) — also depends on WP13

WP4 + WP5 + WP6 + WP7 + WP8 + WP13 + WP14
 └→ WP11 (nightly orchestration) — integrates all runtime components

WP11
 └→ WP12 (phase gates) — phase config wraps the orchestrator
```

Parallelizable tracks:
- **Policy/runner track:** WP1 → WP2 → WP3 → WP4/WP5
- **Observability track:** WP8 → WP9, WP10, WP13 → WP14
- **Quality track:** WP6, WP7 (independent of each other, both need WP1)
- **Integration:** WP11 pulls all tracks together; WP12 wraps WP11

## Cross-Agent Compatibility (Codex, Amp, Claude Code)

Use one shared policy and per-agent adapters. Do not fork safety policy by tool.

### Shared Contract (tool-agnostic)
- Task definition format, including fenced `allowed_commands` block.
- `safe-runner` policy engine (argv-first enforcement + denylist + soft-block approvals).
- Gate schema (`gate-results.json`) and run outcomes (`pr_opened`, `gate_failed`, `limit_exceeded`, `policy_blocked`, `agent_error`, `timeout`).
- Run metadata (`run_id`, timestamps, iteration counts, PR URL).

### Agent Adapter Layer
- `adapter_claude`: command invocation and output normalization for Claude Code CLI.
- `adapter_codex`: command invocation and output normalization for Codex runner.
- `adapter_amp`: command invocation and output normalization for `amp execute`.

Each adapter must provide:
- Non-interactive invocation template.
- Exit-code mapping to shared run outcomes.
- Optional transcript parser to normalized schema (or explicit transcript-disabled mode).
- Capability flags (`supports_subagents`, `supports_tool_calling`, `supports_json_output`, `supports_noninteractive`).

#### Current viability (assess before building)

| Agent | Non-interactive CLI | Structured output | Notes |
|-------|--------------------|--------------------|-------|
| Claude Code | `claude -p "..." --output-format json` | Yes (JSON) | Most mature for this use case. Build first. |
| Codex | `codex --quiet` | Partial | Verify non-interactive mode supports structured exit codes and output capture. |
| Amp | `amp execute` | Unclear | Confirm whether `amp execute` supports non-interactive invocation with machine-readable output before building adapter. |

Build `adapter_claude` first as the reference implementation. Only build other adapters after confirming the agent's CLI supports the required contract.

### Compatibility Acceptance Criteria
- Same task `.md` executes under all enabled adapters without policy changes.
- `safe-runner` blocks/permits the same commands regardless of agent.
- All adapters emit the same summary schema and outcome codes.
- Public PR metadata format is identical across adapters.
