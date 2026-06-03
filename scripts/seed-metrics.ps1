# Quick seed so Prometheus/Grafana panels have LLM request metrics after a stack restart.
$ErrorActionPreference = "Stop"
$Base = "http://localhost:8000"

function Test-Exporter {
    try {
        Invoke-RestMethod -Uri "$Base/health" -TimeoutSec 5 | Out-Null
        return $true
    }
    catch {
        return $false
    }
}

if (-not (Test-Exporter)) {
    Write-Host "Exporter not reachable at $Base. Start the stack first: .\scripts\start-stack.ps1"
    exit 1
}

Write-Host "Seeding LLM metrics (calls Ollama; may take 30-90 seconds)..."
& (Join-Path $PSScriptRoot "generate-traffic.ps1")

$prom = "http://localhost:9090/api/v1/query?query=sum(llm_requests_total)"
try {
    $result = Invoke-RestMethod -Uri $prom -TimeoutSec 10
    $count = @($result.data.result).Count
    if ($count -gt 0) {
        Write-Host "[OK] Prometheus has llm_requests_total series."
    }
    else {
        Write-Host "[WARN] Prometheus still shows no llm_requests_total. Check exporter logs."
    }
}
catch {
    Write-Host "[WARN] Could not query Prometheus: $($_.Exception.Message)"
}
