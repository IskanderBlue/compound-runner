$ErrorActionPreference = "Stop"

if (-not $env:SAFE_RUNNER_CONTEXT) {
    if (-not $env:SAFE_RUNNER_PYTHON) { throw "SAFE_RUNNER_PYTHON is not set." }
    if (-not $env:SAFE_RUNNER_SCRIPT) { throw "SAFE_RUNNER_SCRIPT is not set." }
    if (-not $env:TASK_MD) { throw "TASK_MD is not set." }
    if (-not $env:COMMANDS_LOG) { throw "COMMANDS_LOG is not set." }

    & $env:SAFE_RUNNER_PYTHON $env:SAFE_RUNNER_SCRIPT --task-md $env:TASK_MD --commands-log $env:COMMANDS_LOG -- py @args
    exit $LASTEXITCODE
}

if ($env:REAL_PY) {
    & $env:REAL_PY @args
    exit $LASTEXITCODE
}

if (-not $env:SAFE_RUNNER_PYTHON) { throw "SAFE_RUNNER_PYTHON is not set." }
& $env:SAFE_RUNNER_PYTHON @args
exit $LASTEXITCODE
