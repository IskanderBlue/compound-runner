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

$defaultArgs = @("-C", $repoRoot, "-s", "workspace-write", "-a", "never")
if ($CodexArgs.Count -gt 0) {
    & codex @defaultArgs @CodexArgs
    exit $LASTEXITCODE
}

& codex @defaultArgs
exit $LASTEXITCODE
