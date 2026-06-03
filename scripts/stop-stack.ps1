# Stop all Conda stack processes.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

New-Item -ItemType Directory -Force -Path $StackPidDir | Out-Null

foreach ($item in @(
        @{ Name = "exporter"; File = "exporter.pid"; Port = 8000 },
        @{ Name = "NSE Portal"; File = "nse-portal.pid"; Port = 3080 },
        @{ Name = "Grafana"; File = "grafana.pid"; Port = 3000 },
        @{ Name = "Loki"; File = "loki.pid"; Port = 3100 },
        @{ Name = "Prometheus"; File = "prometheus.pid"; Port = 9090 }
    )) {
    Stop-StackProcess -Name $item.Name -PidFile (Join-Path $StackPidDir $item.File) -Port $item.Port
}

Write-Host "Stack stopped."
