# Send real Ollama requests for all 4 projects (API keys A–D). Updates NSE dashboard usage live.
$ErrorActionPreference = "Stop"
$Base = "http://localhost:8000"

$projects = @(
    @{ api_key = "sk-tiny-A-1"; model = "tinyllama"; project = "Project A"; prompt = "Summarize LLM health checks in one sentence." },
    @{ api_key = "sk-tiny-B-2"; model = "tinyllama"; project = "Project B"; prompt = "What is token usage tracking?" },
    @{ api_key = "sk-phi3-C-1"; model = "phi3:mini"; project = "Project C"; prompt = "Explain GPU monitoring for inference servers briefly." },
    @{ api_key = "sk-phi3-D-2"; model = "phi3:mini"; project = "Project D"; prompt = "List two Prometheus metrics for LLM latency." }
)

function Test-Exporter {
    try {
        Invoke-RestMethod -Uri "$Base/health" -TimeoutSec 5 | Out-Null
        return $true
    }
    catch { return $false }
}

if (-not (Test-Exporter)) {
    Write-Host "Exporter not running. Start stack: .\scripts\start-stack.ps1"
    exit 1
}

foreach ($item in $projects) {
    Write-Host ""
    Write-Host "[$($item.project)] model=$($item.model) key=$($item.api_key)"
    $headers = @{ "X-API-Key" = $item.api_key }
    $body = @{ model = $item.model; prompt = $item.prompt } | ConvertTo-Json -Compress
    try {
        $response = Invoke-RestMethod -Method Post -Uri "$Base/generate" -Headers $headers `
            -ContentType "application/json" -Body $body -TimeoutSec 300
        $obs = $response.observability
        Write-Host "  OK request_id=$($response.request_id) latency_ms=$($obs.latency_ms) project=$($obs.project)"
    }
    catch {
        $msg = $_.ErrorDetails.Message
        if (-not $msg) { $msg = $_.Exception.Message }
        Write-Host "  SKIP: $msg"
    }
}

Write-Host ""
Write-Host "Refresh NSE dashboard: http://localhost:3080 (Users tab auto-refreshes every 5s)"
