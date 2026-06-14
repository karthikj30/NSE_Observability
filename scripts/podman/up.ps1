# Start the full Podman observability stack.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman
New-Item -ItemType Directory -Force -Path (Join-Path $PodmanRoot "logs") | Out-Null

$envPath = Join-Path $PodmanRoot ".env"
$examplePath = Join-Path $PodmanRoot ".env.example"
if (-not (Test-Path $envPath) -and (Test-Path $examplePath)) {
    Copy-Item $examplePath $envPath
}

Write-Host "Starting LLM monitoring stack..."
Invoke-Compose up -d

$nsePortalHostPort = Get-PodmanEnvValue -Key "NSE_PORTAL_HOST_PORT" -DefaultValue "3080"
$grafanaHostPort = Get-PodmanEnvValue -Key "GRAFANA_HOST_PORT" -DefaultValue "3000"
$prometheusHostPort = Get-PodmanEnvValue -Key "PROMETHEUS_HOST_PORT" -DefaultValue "9090"
$exporterHostPort = Get-PodmanEnvValue -Key "EXPORTER_HOST_PORT" -DefaultValue "8000"
$ollamaHostPort = Get-PodmanEnvValue -Key "OLLAMA_HOST_PORT" -DefaultValue "11434"
$litellmHostPort = Get-PodmanEnvValue -Key "LITELLM_HOST_PORT" -DefaultValue "4000"

Write-Host ""
Write-Host "Stack starting. Endpoints:"
Write-Host "  NSE Portal:  http://localhost:$nsePortalHostPort"
Write-Host "  Grafana:     http://localhost:$grafanaHostPort  (admin / admin)"
Write-Host "  Prometheus:  http://localhost:$prometheusHostPort"
Write-Host "  Exporter:    http://localhost:$exporterHostPort"
Write-Host "  Ollama:      http://localhost:$ollamaHostPort"
Write-Host "  LiteLLM:     http://localhost:$litellmHostPort"
Write-Host ""
Write-Host "Pull Ollama models (first run): .\scripts\podman\pull-models.ps1"
Write-Host "Check health:                  .\scripts\podman\status.ps1"
Write-Host "Stop stack:                    .\scripts\podman\down.ps1"
