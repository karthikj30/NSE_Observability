# Pull Ollama models into the running ollama container.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman
$models = @("tinyllama", "phi3:mini")

foreach ($model in $models) {
    Write-Host "Pulling $model..."
    Invoke-Compose exec -T ollama ollama pull $model
}

Write-Host ""
Write-Host "Installed models:"
Invoke-Compose exec -T ollama ollama list
