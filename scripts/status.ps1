# Quick health check for all stack endpoints.
$ErrorActionPreference = "Continue"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

function Test-Url {
    param([string]$Name, [string]$Url)
    try {
        $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        Write-Host ("[OK]   {0} -> {1}" -f $Name, $r.StatusCode)
    }
    catch {
        Write-Host ("[DOWN] {0} -> {1}" -f $Name, $_.Exception.Message)
    }
}

Write-Host "LLM Monitoring Stack Status"
Write-Host "Project: $StackRoot"
Write-Host ""

if (Test-Path $StackPidDir) {
    Get-ChildItem $StackPidDir -Filter "*.pid" | ForEach-Object {
        $id = Get-Content $_.FullName -ErrorAction SilentlyContinue
        $alive = $id -and (Get-Process -Id $id -ErrorAction SilentlyContinue)
        $state = if ($alive) { "running" } else { "stopped" }
        Write-Host ("PID  {0}: {1} ({2})" -f $_.BaseName, $id, $state)
    }
}
Write-Host ""

Test-Url "NSE Portal" "http://localhost:3080/api/keys"
Test-Url "Grafana" "http://localhost:3000/api/health"
Test-Url "Prometheus" "http://localhost:9090/-/healthy"
Test-Url "Exporter" "http://localhost:8000/health"
Test-Url "LiteLLM" "http://localhost:4000/health/liveliness"
Test-Url "Ollama" "http://localhost:11434/api/version"
