param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CodexArgs
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$shimDir = Join-Path $PSScriptRoot "shims"
$tmpDir = Join-Path $repoRoot ".tmp"
$taskDir = Join-Path $repoRoot "tasks"
$taskMd = Join-Path $taskDir "current-task.md"
$commandsLog = Join-Path $tmpDir "commands.log"
$python = "C:\Users\victu\AppData\Local\Programs\Python\Python312\python.exe"

if (-not (Test-Path $python)) {
    throw "Python interpreter not found at: $python"
}

New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
New-Item -ItemType Directory -Force -Path $taskDir | Out-Null
New-Item -ItemType Directory -Force -Path $shimDir | Out-Null

if (-not (Test-Path $taskMd)) {
    @'
## Task

Update this file before unattended runs.

# Optional: set automation branch for this run.
# run_branch: automation/example-task

```allowed_commands
# One explicit argv template per line for approved soft-block commands.
```
'@ | Set-Content -Path $taskMd -Encoding UTF8
}

$realGit = (Get-Command git -CommandType Application | Select-Object -First 1 -ExpandProperty Source)
$realGh = (Get-Command gh -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
$realPy = (Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)

$env:SAFE_RUNNER_PYTHON = $python
$env:SAFE_RUNNER_SCRIPT = Join-Path $repoRoot "scripts\compound\safe-runner"
$env:TASK_MD = $taskMd
$env:COMMANDS_LOG = $commandsLog
$env:REAL_GIT = $realGit
$env:REAL_GH = $realGh
$env:REAL_PY = $realPy
$env:PATH = "$shimDir;$env:PATH"

# Optional task-defined branch selection.
$taskContent = Get-Content -Path $taskMd -Raw
$branchMatches = [regex]::Matches($taskContent, '(?im)^\s*(run_branch|branch)\s*:\s*([A-Za-z0-9._/-]+)\s*$')
if ($branchMatches.Count -gt 1) {
    throw "Task file has multiple run_branch/branch entries; expected at most one."
}
if ($branchMatches.Count -eq 1) {
    $requestedBranch = $branchMatches[0].Groups[2].Value
    if ($requestedBranch -in @("main", "master")) {
        throw "Task run_branch cannot be main/master."
    }
    if ($requestedBranch.StartsWith("-") -or $requestedBranch.EndsWith("/") -or $requestedBranch.Contains("..") -or $requestedBranch.Contains("@{")) {
        throw "Task run_branch value is invalid: $requestedBranch"
    }

    $currentBranch = (& $realGit -C $repoRoot rev-parse --abbrev-ref HEAD).Trim()
    if ($currentBranch -ne $requestedBranch) {
        & $realGit -C $repoRoot show-ref --verify --quiet "refs/heads/$requestedBranch"
        if ($LASTEXITCODE -eq 0) {
            & $realGit -C $repoRoot switch $requestedBranch
        }
        else {
            & $realGit -C $repoRoot switch -c $requestedBranch
        }
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to switch/create task run_branch: $requestedBranch"
        }
    }
}

$defaultArgs = @("-C", $repoRoot, "-s", "workspace-write", "-a", "never")
if ($CodexArgs.Count -gt 0) {
    & codex @defaultArgs @CodexArgs
    exit $LASTEXITCODE
}

& codex @defaultArgs
exit $LASTEXITCODE
