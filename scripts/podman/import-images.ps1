# Load exported images on a new machine (no internet required).
param(
    [string]$Archive = "llm-monitoring-images.tar"
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib.ps1")

if (-not (Test-Path $Archive)) {
    throw "Archive not found: $Archive"
}

Require-Podman
Write-Host "Loading images from $Archive ..."
podman load -i $Archive
Write-Host "Done. Start stack with: .\scripts\podman\up.ps1"
