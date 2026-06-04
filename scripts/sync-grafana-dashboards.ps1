# Regenerate Grafana JSON, fix provisioning path, restart Grafana with anonymous embed auth.
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\lib\stack.ps1"

$py = Join-Path (Get-CondaPrefix) "python.exe"
& $py (Join-Path $StackRoot "scripts\build-dashboards.py")
if ($LASTEXITCODE -ne 0) { throw "build-dashboards.py failed" }

Sync-GrafanaDashboards
Apply-GrafanaBranding
Start-GrafanaServer

Write-Host ""
Write-Host "Grafana: http://127.0.0.1:3000/d/llm-all-models"
Write-Host "NSE Models tab: http://localhost:3080 (open Models after hard refresh Ctrl+F5)"
