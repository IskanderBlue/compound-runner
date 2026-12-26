<# .SYNOPSIS
    Wrapper that launches an agent via its start-*.ps1 script (with safe-runner,
    shims, permission delegate, branch switching), then chains the compound
    review step when the agent exits.

.EXAMPLE
    # From the TARGET repo directory (e.g., CodeChronicle):

    # Amp — start-amp.ps1 already passes -x; add prompt or omit for interactive
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent amp
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent amp -AgentArgs '"Fix the login bug"'

    # Codex — start-codex.ps1 already passes -C/-s/-a defaults; add prompt
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent codex -AgentArgs '"Refactor the cache layer"'

    # OpenCode - pass prompt or run interactive
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent opencode -AgentArgs '"Refactor the cache layer"'

    # Claude — no start script yet, runs claude directly; -p for non-interactive
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent claude -AgentArgs '-p "Fix bug" --output-format json'

    # Specify a task file (instead of tasks/current-task.md):
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent codex -TaskFile tasks/fix-parser.md

    # Dry run (review extracts + checks only, no PR):
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent amp -DryRun

    # Skip the review step entirely:
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent amp -SkipReview

    # Override logs location:
    ..\compound-runner\scripts\compound\run-task.ps1 -Agent amp -LogsRepoRoot C:\my\logs

.PARAMETER Agent
    Agent name: amp, codex, opencode, or claude.

.PARAMETER AgentArgs
    Arguments forwarded to the agent's start script (or raw command for claude).

.PARAMETER LogsRepoRoot
    Private logs repo root. Default: compound-runner\logs\<target-repo-name>.

.PARAMETER Phase
    Phase name: phase0, phase1, phase2, phase3 (default: phase1).

.PARAMETER DryRun
    Run review in dry-run mode (extract + check only, no PR).

.PARAMETER SkipReview
    Skip the review step entirely (just run the task with safe-runner).
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("amp", "codex", "opencode", "claude")]
    [string]$Agent,
    [string]$TaskFile,
    [string]$AgentArgs,
    [string]$LogsRepoRoot,
    [string]$Phase = "phase1",
    [switch]$DryRun,
    [switch]$SkipReview
)

Set-StrictMode -Version 2
$ErrorActionPreference = "Stop"

# --- Resolve compound-runner repo root (this script lives at scripts/compound/) ---

$compoundRunnerRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$scriptsDir = $PSScriptRoot
$targetRepoRoot = (Get-Location).Path
$targetRepoName = Split-Path -Leaf $targetRepoRoot

# --- Default logs location: compound-runner/logs/<repo-name> ---

if (-not $LogsRepoRoot) {
    $LogsRepoRoot = $env:COMPOUND_LOGS_REPO_ROOT
}
if (-not $LogsRepoRoot) {
    $LogsRepoRoot = Join-Path $compoundRunnerRoot "logs\$targetRepoName"
}

# Ensure logs dir exists
New-Item -ItemType Directory -Force -Path $LogsRepoRoot | Out-Null

# --- Generate run ID ---

$RunId = "run-" + (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + ([guid]::NewGuid().ToString().Substring(0, 8))

# --- Set env vars for both steps ---

$env:COMPOUND_RUN_ID = $RunId
$env:COMPOUND_LOGS_REPO_ROOT = $LogsRepoRoot
$env:COMPOUND_REPO_ROOT = $targetRepoRoot

# --- Phase / write mode ---

$WriteMode = "true"
if ($Phase -eq "phase0") {
    $WriteMode = "false"
}
$env:COMPOUND_PHASE = $Phase
$env:COMPOUND_WRITE_MODE = $WriteMode

# --- Resolve task file ---

if ($TaskFile) {
    $resolvedTaskFile = (Resolve-Path $TaskFile -ErrorAction Stop).Path
} else {
    $resolvedTaskFile = Join-Path $targetRepoRoot "tasks\current-task.md"
}
if (-not (Test-Path $resolvedTaskFile)) {
    throw "Task file not found: $resolvedTaskFile"
}
$env:COMPOUND_TASK_MD = $resolvedTaskFile

Write-Host "=== Compound Runner ===" -ForegroundColor Cyan
Write-Host "  run_id:    $RunId"
Write-Host "  agent:     $Agent"
Write-Host "  target:    $targetRepoRoot"
Write-Host "  logs:      $LogsRepoRoot"
Write-Host "  phase:     $Phase (write_mode=$WriteMode)"
Write-Host ""

# --- Step 1: Launch agent through its start script (safe-runner, shims, etc.) ---

Write-Host ">>> Step 1: Task execution ($Agent)" -ForegroundColor Yellow
$taskStart = Get-Date

$agentArgsArray = @()
if ($AgentArgs) {
    # Split quoted args properly for splatting
    $agentArgsArray = @($AgentArgs -split ' (?=(?:[^"]*"[^"]*")*[^"]*$)')
}

switch ($Agent) {
    "amp" {
        $startScript = Join-Path $scriptsDir "start-amp.ps1"
        if (-not (Test-Path $startScript)) {
            throw "start-amp.ps1 not found at: $startScript"
        }
        & $startScript @agentArgsArray
        $taskExit = $LASTEXITCODE
    }
    "codex" {
        $startScript = Join-Path $scriptsDir "start-codex.ps1"
        if (-not (Test-Path $startScript)) {
            throw "start-codex.ps1 not found at: $startScript"
        }
        & $startScript @agentArgsArray
        $taskExit = $LASTEXITCODE
    }
    "opencode" {
        $startScript = Join-Path $scriptsDir "start-opencode.ps1"
        if (-not (Test-Path $startScript)) {
            throw "start-opencode.ps1 not found at: $startScript"
        }
        & $startScript @agentArgsArray
        $taskExit = $LASTEXITCODE
    }
    "claude" {
        # No start-claude.ps1 yet — run claude directly.
        # Claude Code doesn't need shims (uses its own sandbox), but safe-runner
        # isn't enforced here. TODO: create start-claude.ps1 when adapter is built.
        if ($agentArgsArray.Count -gt 0) {
            & claude @agentArgsArray
        } else {
            & claude
        }
        $taskExit = $LASTEXITCODE
    }
}

if ($null -eq $taskExit) { $taskExit = 0 }
$taskEnd = Get-Date
$taskDuration = $taskEnd - $taskStart
Write-Host "<<< Step 1 finished (exit=$taskExit, duration=$([math]::Round($taskDuration.TotalSeconds))s)" -ForegroundColor Yellow
Write-Host ""

# --- Write run-summary.json so the review scanner can find this run ---

$dateStr = (Get-Date -Format "yyyy-MM-dd")
$artifactDir = Join-Path $LogsRepoRoot "$dateStr\$RunId"
New-Item -ItemType Directory -Force -Path $artifactDir | Out-Null

$outcome = "pr_opened"
if ($taskExit -eq 124) { $outcome = "timeout" }
elseif ($taskExit -ne 0) { $outcome = "agent_error" }

$runSummary = @{
    run_id = $RunId
    start_time = $taskStart.ToUniversalTime().ToString("o")
    end_time = $taskEnd.ToUniversalTime().ToString("o")
    outcome = $outcome
    agent = $Agent
    task = ($AgentArgs -replace '"', '')
    task_step = @{
        exit_code = $taskExit
        duration_ms = [math]::Round($taskDuration.TotalMilliseconds)
        timed_out = ($taskExit -eq 124)
    }
}
$summaryJson = $runSummary | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $artifactDir "run-summary.json"), $summaryJson, [System.Text.UTF8Encoding]::new($false))
Write-Host "  run-summary: $artifactDir\run-summary.json" -ForegroundColor DarkGray

# --- Step 2: Compound review ---

if ($SkipReview) {
    Write-Host ">>> Step 2: Skipped (-SkipReview)" -ForegroundColor DarkGray
} elseif ($taskExit -eq 124) {
    Write-Host ">>> Step 2: Skipped (task timed out)" -ForegroundColor DarkGray
} else {
    Write-Host ">>> Step 2: Compound review" -ForegroundColor Yellow

    # Use the Python from compound-runner's environment
    $python = "C:\Program Files\Python312\python.exe"
    if (-not (Test-Path $python)) {
        # Fallback to whatever python is on PATH
        $python = "python"
    }

    $env:PYTHONPATH = Join-Path $compoundRunnerRoot "src"
    $reviewArgs = @(
        "-m", "compound_runner.review",
        "--repo-root", $targetRepoRoot,
        "--logs-repo-root", $LogsRepoRoot,
        "--run-id", $RunId
    )
    if ($DryRun -or $WriteMode -eq "false") {
        $reviewArgs += "--dry-run"
    }

    try {
        & $python @reviewArgs
        $reviewExit = $LASTEXITCODE
        if ($null -eq $reviewExit) { $reviewExit = 0 }
    } catch {
        Write-Warning "Review step failed: $_"
        $reviewExit = 1
    }

    Write-Host "<<< Step 2 finished (exit=$reviewExit)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "=== Done (run_id=$RunId) ===" -ForegroundColor Cyan
