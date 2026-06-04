# Initialize PostgreSQL schema + seed (or SQLite fallback via USE_SQLITE=true).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

if (-not $env:DATABASE_URL -and -not $env:USE_SQLITE) {
    $env:USE_SQLITE = "true"
    Write-Host "DATABASE_URL not set; using SQLite at .data/llm_monitoring.db"
}

$env:PYTHONPATH = $StackRoot
$python = Join-Path (Get-CondaPrefix) "python.exe"
& $python -c "from monitoring.store import ensure_db; ensure_db(); print('Database ready.')"
