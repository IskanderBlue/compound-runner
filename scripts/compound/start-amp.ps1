param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AmpArgs
)

$ErrorActionPreference = "Stop"

$compoundRunnerRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$repoRoot = (Get-Location).Path
$shimDir = Join-Path $PSScriptRoot "shims"
$tmpDir = Join-Path $repoRoot ".tmp"
$taskDir = Join-Path $repoRoot "tasks"
$taskMd = if ($env:COMPOUND_TASK_MD) { $env:COMPOUND_TASK_MD } else { Join-Path $taskDir "current-task.md" }
$commandsLog = Join-Path $tmpDir "commands.log"
# Prefer target repo's venv, then common venv names, then system Python.
$venvPython = $null
foreach ($venvName in @("venv", ".venv")) {
    $candidate = Join-Path $repoRoot "$venvName\Scripts\python.exe"
    if (Test-Path $candidate) { $venvPython = $candidate; break }
}
$python = if ($venvPython) { $venvPython } else { "C:\Program Files\Python312\python.exe" }
$delegateScript = Join-Path $PSScriptRoot "amp-permission-delegate.py"

if (-not (Test-Path $python)) {
    throw "Python interpreter not found at: $python"
}

# If using a venv, put its Scripts dir on PATH so Amp sees venv binaries.
if ($venvPython) {
    $venvScripts = Split-Path $venvPython
    $env:PATH = "$venvScripts;$env:PATH"
    $env:VIRTUAL_ENV = Split-Path $venvScripts
}

New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

if (-not $env:COMPOUND_TASK_MD) {
    New-Item -ItemType Directory -Force -Path $taskDir | Out-Null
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
}

# Write delegate wrapper so Amp can find it on PATH.
$delegateCmd = Join-Path $tmpDir "amp-permission-delegate.cmd"
@"
@echo off
"$python" "$delegateScript"
exit /b %errorlevel%
"@ | Set-Content -Path $delegateCmd -Encoding ASCII

# Set env vars the delegate reads at invocation time.
$env:SAFE_RUNNER_PYTHON = $python
$env:TASK_MD = $taskMd
$env:COMMANDS_LOG = $commandsLog

# Delegate needs tmpDir on PATH; shims kept for consistency with codex launcher.
$env:PATH = "$tmpDir;$shimDir;$env:PATH"

# Resolve real git for branch switching (before shims shadow it).
$realGit = (Get-Command git -CommandType Application | Select-Object -First 1 -ExpandProperty Source)
$env:REAL_GIT = $realGit

# Mark the target repo as safe so git works regardless of directory ownership.
$safeDirs = & $realGit config --global --get-all safe.directory 2>$null
if (-not $safeDirs -or ($safeDirs -notcontains $repoRoot)) {
    & $realGit config --global --add safe.directory $repoRoot
}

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

    $currentBranch = (& $realGit rev-parse --abbrev-ref HEAD).Trim()
    if ($currentBranch -ne $requestedBranch) {
        & $realGit show-ref --verify --quiet "refs/heads/$requestedBranch"
        if ($LASTEXITCODE -eq 0) {
            & $realGit switch $requestedBranch
        }
        else {
            & $realGit switch -c $requestedBranch
        }
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to switch/create task run_branch: $requestedBranch"
        }
    }
}

# Inject delegate permission into global Amp settings for this session.
$ampSettingsDir = Join-Path $env:USERPROFILE ".config\amp"
$ampSettingsFile = Join-Path $ampSettingsDir "settings.json"
$ampSettingsBackup = Join-Path $tmpDir "amp-settings-backup.json"

New-Item -ItemType Directory -Force -Path $ampSettingsDir | Out-Null

$hadSettings = Test-Path $ampSettingsFile
if ($hadSettings) {
    Copy-Item $ampSettingsFile $ampSettingsBackup -Force
    $ampSettings = Get-Content $ampSettingsFile -Raw | ConvertFrom-Json
}
else {
    $ampSettings = New-Object PSObject
}

$delegateRule = [PSCustomObject]@{ tool = "Bash"; action = "delegate"; to = "amp-permission-delegate" }
if ($ampSettings.PSObject.Properties["amp.permissions"]) {
    $ampSettings."amp.permissions" = @($delegateRule)
}
else {
    $ampSettings | Add-Member -NotePropertyName "amp.permissions" -NotePropertyValue @($delegateRule)
}
$json = $ampSettings | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($ampSettingsFile, $json, [System.Text.UTF8Encoding]::new($false))

try {
    # Launch Amp. Run from cwd (the target repo), not compound-runner.
    if ($AmpArgs.Count -gt 0) {
        & amp -x @AmpArgs
        $ampExit = $LASTEXITCODE
    }
    else {
        & amp
        $ampExit = $LASTEXITCODE
    }
}
finally {
    # Restore original settings.
    if (Test-Path $ampSettingsBackup) {
        Copy-Item $ampSettingsBackup $ampSettingsFile -Force
        Remove-Item $ampSettingsBackup -Force
    }
    elseif (-not $hadSettings) {
        # No prior settings existed; remove what we created.
        Remove-Item $ampSettingsFile -Force -ErrorAction SilentlyContinue
    }
}

exit $ampExit
