# Health check for Podman stack services.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman

function Test-ServiceUrl {
    param([string]$Name, [string]$Url)
    try {
        Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5 | Out-Null
        Write-Host "[OK]   $Name  $Url"
    }
    catch {
        Write-Host "[FAIL] $Name  $Url"
    }
}

Write-Host "Container status:"
Invoke-Compose ps

$nsePortalHostPort = Get-PodmanEnvValue -Key "NSE_PORTAL_HOST_PORT" -DefaultValue "3080"
$grafanaHostPort = Get-PodmanEnvValue -Key "GRAFANA_HOST_PORT" -DefaultValue "3000"
$prometheusHostPort = Get-PodmanEnvValue -Key "PROMETHEUS_HOST_PORT" -DefaultValue "9090"
$exporterHostPort = Get-PodmanEnvValue -Key "EXPORTER_HOST_PORT" -DefaultValue "8000"
$ollamaHostPort = Get-PodmanEnvValue -Key "OLLAMA_HOST_PORT" -DefaultValue "11434"
$litellmHostPort = Get-PodmanEnvValue -Key "LITELLM_HOST_PORT" -DefaultValue "4000"

Write-Host ""
Write-Host "HTTP health:"
Test-ServiceUrl "NSE Portal" "http://localhost:$nsePortalHostPort/api/keys"
Test-ServiceUrl "Grafana" "http://localhost:$grafanaHostPort/api/health"
Test-ServiceUrl "Prometheus" "http://localhost:$prometheusHostPort/-/healthy"
Test-ServiceUrl "Exporter" "http://localhost:$exporterHostPort/metrics"
Test-ServiceUrl "Ollama" "http://localhost:$ollamaHostPort/api/tags"
Test-ServiceUrl "LiteLLM" "http://localhost:$litellmHostPort/health/liveliness"
