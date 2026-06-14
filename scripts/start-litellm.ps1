# Start LiteLLM proxy on :4000 (virtual API keys -> Ollama, DB usage callback).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

if (-not $env:DATABASE_URL -and -not $env:USE_SQLITE) {
    $env:USE_SQLITE = "true"
}
# PostgreSQL for callbacks via LLM_DB_URL; avoid DATABASE_URL so LiteLLM skips Prisma.
if ($env:DATABASE_URL) {
    $env:LLM_DB_URL = $env:DATABASE_URL
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
if (-not $env:LITELLM_MASTER_KEY) {
    $env:LITELLM_MASTER_KEY = "sk-master"
}
$env:PYTHONPATH = "$StackRoot;$env:PYTHONPATH"
$env:LITELLM_CALLBACKS = "db_usage_callback"

& (Join-Path $PSScriptRoot "init-db.ps1")

$conda = Initialize-Conda
$litellm = Join-Path (Get-CondaPrefix) "Scripts\litellm.exe"
if (-not (Test-Path $litellm)) {
    $litellm = "litellm"
}

Write-Host "Starting LiteLLM on :4000..."
Set-Location $StackRoot
& $litellm --config (Join-Path $StackRoot "litellm\config.yaml") --port 4000
