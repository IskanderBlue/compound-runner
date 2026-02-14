# Compound Runner

Agent-agnostic unattended automation runner with safety guardrails.

## Initial Scope
- safe-runner policy enforcement (argv-first command checks)
- quality gate orchestration
- adapter layer for Codex/Amp/Claude Code
- split-repo observability model (public code repo + private logs repo)

## Test Runner
- PowerShell: `.\scripts\test.ps1`

## Safe-Runner Enforced Codex Launch
- Start Codex through launcher: `.\scripts\compound\start-codex.ps1`
- This prepends `scripts/compound/shims` on `PATH` so `git`/`gh`/`pip`/`python`/`py` route through `safe-runner`.
- Task soft-block preapprovals are loaded from `tasks/current-task.md`.
