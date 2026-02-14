$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$python = "C:\Users\victu\AppData\Local\Programs\Python\Python312\python.exe"
$tmp = Join-Path $repoRoot ".tmp\pytest-temp"

if (-not (Test-Path $python)) {
    throw "Python interpreter not found at: $python"
}

New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$env:TMP = $tmp
$env:TEMP = $tmp
$env:PYTHONPATH = Join-Path $repoRoot "src"

& $python -m pytest -q
