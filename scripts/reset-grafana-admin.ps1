# Reset Grafana admin password to admin/admin and restart Grafana.
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\lib\stack.ps1"

$gf = Get-GrafanaServer
$cli = Join-Path $gf.Home "bin\grafana-cli.exe"
$data = Join-Path $StackDataDir "grafana"

if (-not (Test-Path $cli)) {
    throw "grafana-cli not found at $cli"
}

$customIni = Join-Path $StackRoot "grafana\custom.ini"
$env:GF_PATHS_DATA = $data
$env:GF_PATHS_CONFIG = $customIni
& $cli --homepath="$($gf.Home)" admin reset-admin-password admin
Write-Host "Admin password reset to: admin"

Sync-GrafanaDashboards
Start-GrafanaServer
Write-Host "Login at http://127.0.0.1:3000/login with admin / admin"
