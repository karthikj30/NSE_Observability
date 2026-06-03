# Start full observability stack: Prometheus, Loki, Grafana, Ollama exporter (Conda, no Docker).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

function Test-StackTools {
    try {
        Get-PrometheusBinary | Out-Null
        Get-GrafanaServer | Out-Null
        Get-LokiBinary | Out-Null
        return $true
    }
    catch {
        return $false
    }
}

if (-not (Test-StackTools)) {
    Write-Host "Binaries missing or incomplete. Running install-tools.ps1..."
    & (Join-Path $PSScriptRoot "install-tools.ps1")
}

New-Item -ItemType Directory -Force -Path $StackPidDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $StackDataDir "prometheus") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $StackDataDir "grafana") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $StackDataDir "loki") | Out-Null

Sync-GrafanaDashboards
Apply-GrafanaBranding

$promBin = Get-PrometheusBinary
$grafana = Get-GrafanaServer
$lokiBin = Get-LokiBinary

$promPid = Join-Path $StackPidDir "prometheus.pid"
$lokiPid = Join-Path $StackPidDir "loki.pid"
$grafPid = Join-Path $StackPidDir "grafana.pid"
$exportPid = Join-Path $StackPidDir "exporter.pid"

$promConfig = Join-Path $StackRoot "prometheus\prometheus.yml"
$promData = Join-Path $StackDataDir "prometheus"
$lokiConfig = Join-Path $StackRoot "loki\loki-config.yml"
$lokiData = Join-Path $StackDataDir "loki"
$grafData = Join-Path $StackDataDir "grafana"
$logsDir = Join-Path $StackRoot "logs"
New-Item -ItemType Directory -Force -Path $logsDir | Out-Null

Write-Host "Starting Prometheus on :9090..."
Start-StackProcess `
    -Name "Prometheus" `
    -PidFile $promPid `
    -FilePath $promBin `
    -ArgumentList @(
        "--config.file=$promConfig",
        "--storage.tsdb.path=$promData",
        "--web.listen-address=:9090"
    ) `
    -WorkingDirectory (Join-Path $StackRoot "prometheus")

Write-Host "Starting Loki on :3100..."
Start-StackProcess `
    -Name "Loki" `
    -PidFile $lokiPid `
    -FilePath $lokiBin `
    -ArgumentList @(
        "-config.file=$lokiConfig",
        "-config.expand-env=false"
    ) `
    -WorkingDirectory $lokiData

$customIni = Join-Path $StackRoot "grafana\custom.ini"
$grafanaEnv = @{
    GF_PATHS_PROVISIONING        = (Join-Path $StackRoot "grafana\provisioning")
    GF_PATHS_DATA                = $grafData
    GF_PATHS_CONFIG              = $customIni
    GF_SERVER_HTTP_PORT          = "3000"
    GF_SERVER_DOMAIN             = "localhost"
    GF_SERVER_ROOT_URL           = "http://localhost:3000/"
    GF_SERVER_SERVE_FROM_SUB_PATH = "false"
    GF_SECURITY_ADMIN_USER                = "admin"
    GF_SECURITY_ADMIN_PASSWORD            = "admin"
    GF_SECURITY_ALLOW_EMBEDDING           = "true"
    GF_SECURITY_CONTENT_SECURITY_POLICY   = "false"
    GF_AUTH_ANONYMOUS_ENABLED             = "true"
    GF_AUTH_ANONYMOUS_ORG_ROLE            = "Viewer"
}

Write-Host "Starting Grafana on :3000..."
Start-StackProcess `
    -Name "Grafana" `
    -PidFile $grafPid `
    -FilePath $grafana.Binary `
    -ArgumentList @("server", "--homepath=$($grafana.Home)") `
    -WorkingDirectory $grafana.Home `
    -Environment $grafanaEnv

$condaPython = Join-Path (Get-CondaPrefix) "python.exe"
$exporterEnv = @{
    OLLAMA_BASE_URL = "http://127.0.0.1:11434"
    LOG_DIR         = $logsDir
    LOKI_URL        = "http://127.0.0.1:3100/loki/api/v1/push"
    LOG_PROMPT_TEXT = "true"
}

Write-Host "Starting Ollama exporter on :8000..."
Start-StackProcess `
    -Name "exporter" `
    -PidFile $exportPid `
    -FilePath $condaPython `
    -ArgumentList @((Join-Path $StackRoot "ollama-exporter\exporter.py")) `
    -WorkingDirectory $StackRoot `
    -Environment $exporterEnv

Start-NsePortal

Start-Sleep -Seconds 2
if (-not (Test-PrometheusMetrics)) {
    Write-Host ""
    Write-Host "No LLM metrics in Prometheus yet (normal after restart)."
    Write-Host "Populate dashboards: .\scripts\seed-metrics.ps1"
}

Write-Host ""
Write-Host "Stack running (Conda, no Docker):"
Write-Host "  NSE Portal:  http://localhost:3080  (recommended UI)"
Write-Host "  Grafana:     http://localhost:3000  (admin / admin)"
Write-Host "  Prometheus:  http://localhost:9090"
Write-Host "  Loki:        http://localhost:3100"
Write-Host "  Exporter:    http://localhost:8000"
Write-Host "  Ollama:      http://localhost:11434"
Write-Host ""
Write-Host "Dashboards: Dashboards > LLM Observability"
Write-Host "  - LLM - TinyLlama"
Write-Host "  - LLM - Phi-3 Mini"
Write-Host "  - LLM - All Models"
Write-Host ""
Write-Host "Generate traffic: .\scripts\generate-traffic.ps1"
Write-Host "Stop stack:       .\scripts\stop-stack.ps1"
