# Export all stack images to a tarball for offline transfer.
param(
    [string]$Output = "llm-monitoring-images.tar"
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman

$imageTag = if ($env:LLM_MONITORING_IMAGE) { $env:LLM_MONITORING_IMAGE } else { "llm-monitoring-python:latest" }
$images = @(
    $imageTag,
    "docker.io/library/postgres:16-alpine",
    "docker.io/ollama/ollama:latest",
    "docker.io/prom/prometheus:v3.12.0",
    "docker.io/grafana/grafana:11.4.0"
)

Write-Host "Saving images to $Output ..."
Push-Location $PodmanRoot
try {
    podman save -o $Output @images
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "Transfer $Output to the target machine, then run:"
Write-Host "  .\scripts\podman\import-images.ps1 -Archive $Output"
Write-Host "  .\scripts\podman\up.ps1"
