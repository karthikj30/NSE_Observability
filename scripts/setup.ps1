# One-time setup: conda env, Grafana/Loki binaries, dashboard JSON.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

Set-Location $StackRoot

Initialize-Conda | Out-Null

Write-Host "Creating conda environment '$StackEnvName'..."
try {
    Invoke-Conda -CondaArgs @("env", "create", "-f", "environment.yml")
}
catch {
    Write-Host "Updating existing environment..."
    Invoke-Conda -CondaArgs @("env", "update", "-f", "environment.yml", "--prune")
}

Write-Host "Installing Grafana and Loki binaries..."
& (Join-Path $PSScriptRoot "install-tools.ps1")

Write-Host "Applying NSE Grafana branding..."
& (Join-Path $PSScriptRoot "apply-grafana-branding.ps1")

Write-Host "Generating Grafana dashboards..."
Invoke-PythonScript -ScriptRelativePath "scripts\build-dashboards.py"
Invoke-PythonScript -ScriptRelativePath "scripts\build-api-dashboard.py"

Write-Host "Initializing usage database..."
& (Join-Path $PSScriptRoot "init-db.ps1")

Write-Host ""
Write-Host "Setup complete."
Write-Host ""
Write-Host "Pull Ollama models:"
Write-Host "  ollama pull tinyllama"
Write-Host "  ollama pull phi3:mini"
Write-Host ""
Write-Host "Start the stack:"
Write-Host "  .\scripts\start-stack.ps1"
