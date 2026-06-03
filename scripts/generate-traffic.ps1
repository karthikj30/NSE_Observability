# Send test prompts to each monitored model so Grafana dashboards populate.
$ErrorActionPreference = "Stop"
$Base = "http://localhost:8000"

$models = @(
    @{
        model = "tinyllama"
        prompt = "List three signs that an LLM inference server is healthy."
    },
    @{
        model = "phi3:mini"
        prompt = "Explain observability for LLM APIs in two short sentences."
    }
)

foreach ($item in $models) {
    Write-Host "Generating traffic for $($item.model)..."
    $body = @{
        model = $item.model
        prompt = $item.prompt
    } | ConvertTo-Json -Compress

    $response = Invoke-RestMethod -Method Post -Uri "$Base/generate" -ContentType "application/json" -Body $body
    Write-Host "  request_id: $($response.request_id)"
    if ($response.observability) {
        Write-Host "  latency_ms: $($response.observability.latency_ms)"
    }
}

Write-Host ""
Write-Host "Done. Open Grafana dashboards:"
Write-Host "  LLM - TinyLlama"
Write-Host "  LLM - Phi-3 Mini"
Write-Host "  LLM - All Models"
