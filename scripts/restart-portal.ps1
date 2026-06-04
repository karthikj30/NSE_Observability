# Restart only the NSE portal (picks up server.py and new API routes).
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\lib\stack.ps1"

Initialize-Conda | Out-Null
$portalPid = Join-Path $StackPidDir "nse-portal.pid"
if (Test-Path $portalPid) {
    $pidVal = Get-Content $portalPid -Raw
    if ($pidVal -match "^\d+$") {
        Stop-Process -Id ([int]$pidVal) -Force -ErrorAction SilentlyContinue
    }
    Remove-Item $portalPid -Force -ErrorAction SilentlyContinue
}
Stop-ProcessOnPort -Port 3080
Start-NsePortal
Write-Host "NSE portal restarted: http://localhost:3080"
Write-Host "Verify APIs: http://localhost:3080/api/observability/executive"
