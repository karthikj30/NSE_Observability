# Stop and remove Podman stack containers (keeps volumes).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

Require-Podman
Write-Host "Stopping LLM monitoring stack..."
Invoke-Compose down
Write-Host "Done. Data volumes preserved."
