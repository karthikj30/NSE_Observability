# Build the custom Python image and pull upstream service images.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman

$envPath = Join-Path $PodmanRoot ".env"
$examplePath = Join-Path $PodmanRoot ".env.example"
if (-not (Test-Path $envPath) -and (Test-Path $examplePath)) {
    Copy-Item $examplePath $envPath
    Write-Host "Created .env from .env.example"
}

$imageTag = if ($env:LLM_MONITORING_IMAGE) { $env:LLM_MONITORING_IMAGE } else { "llm-monitoring-python:latest" }

Write-Host "Building $imageTag (podman build, ~1-3 min)..."
Push-Location $PodmanRoot
try {
    podman build -t $imageTag -f Containerfile .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}

Write-Host "Pulling upstream images (postgres, ollama, prometheus, grafana)..."
Invoke-Compose pull postgres ollama prometheus grafana

Write-Host ""
Write-Host "Build complete."
Write-Host "Start stack: .\scripts\podman\up.ps1"
Write-Host "Pull models: .\scripts\podman\pull-models.ps1"
