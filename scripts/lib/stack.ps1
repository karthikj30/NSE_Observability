# Shared paths and helpers for the Conda observability stack.
$script:StackRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$script:StackPidDir = Join-Path $StackRoot ".run"
$script:StackDataDir = Join-Path $StackRoot ".data"
$script:StackToolsDir = Join-Path $StackRoot ".tools"
$script:StackEnvName = "llm-monitoring-poc"

$script:StackPrometheusVersion = "3.12.0"
$script:StackGrafanaVersion = "11.4.0"
$script:StackLokiVersion = "3.3.2"
$script:CondaExe = $null

function Initialize-Conda {
    if ($script:CondaExe -and (Test-Path $script:CondaExe)) {
        return $script:CondaExe
    }
    $cmd = Get-Command conda -ErrorAction SilentlyContinue
    if ($cmd) {
        $script:CondaExe = $cmd.Source
        return $script:CondaExe
    }
    $candidates = @(
        (Join-Path $env:USERPROFILE "miniconda3\Scripts\conda.exe"),
        (Join-Path $env:USERPROFILE "anaconda3\Scripts\conda.exe"),
        (Join-Path $env:LOCALAPPDATA "miniconda3\Scripts\conda.exe"),
        (Join-Path $env:LOCALAPPDATA "anaconda3\Scripts\conda.exe"),
        "C:\ProgramData\miniconda3\Scripts\conda.exe",
        "C:\ProgramData\anaconda3\Scripts\conda.exe"
    )
    foreach ($path in $candidates) {
        if (Test-Path $path) {
            $condaDir = Split-Path $path -Parent
            $env:PATH = "$condaDir;$env:PATH"
            $script:CondaExe = $path
            return $script:CondaExe
        }
    }
    return $null
}

function Invoke-Conda {
    param([string[]]$CondaArgs)
    $conda = Initialize-Conda
    if (-not $conda) {
        throw @"
Conda was not found on PATH.

Install Miniconda: https://docs.conda.io/en/latest/miniconda.html
Then open a NEW PowerShell window and run:
  conda init powershell
Restart the terminal, then run:
  .\scripts\setup.ps1
"@
    }
    & $conda @CondaArgs
    if ($LASTEXITCODE -ne 0) {
        throw "conda $($CondaArgs -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Get-CondaPrefix {
    $conda = Initialize-Conda
    if (-not $conda) {
        throw "Conda env '$($script:StackEnvName)' not found. Run .\scripts\setup.ps1 first."
    }
    $prefix = (& $conda run -n $script:StackEnvName python -c "import sys; print(sys.prefix)" 2>$null).Trim()
    if (-not $prefix) {
        throw "Conda env '$($script:StackEnvName)' not found. Run .\scripts\setup.ps1 first."
    }
    return $prefix
}

function Get-PrometheusBinary {
    $portable = Join-Path $StackToolsDir "prometheus\prometheus.exe"
    if (Test-Path $portable) {
        return $portable
    }
    $pattern = Join-Path $StackToolsDir "prometheus-*\prometheus.exe"
    $match = Get-Item $pattern -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($match) {
        return $match.FullName
    }
    throw "Prometheus not installed. Run .\scripts\setup.ps1"
}

function Get-GrafanaServer {
    $pattern = Join-Path $StackToolsDir "grafana-*\bin\grafana-server.exe"
    $match = Get-Item $pattern -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $match) {
        throw "Grafana not installed. Run .\scripts\install-tools.ps1"
    }
    return @{
        Binary = $match.FullName
        Home = (Resolve-Path (Join-Path $match.FullName "..\..")).Path
    }
}

function Get-LokiBinary {
    $candidate = Join-Path $StackToolsDir "loki\loki.exe"
    if (-not (Test-Path $candidate)) {
        throw "Loki not installed. Run .\scripts\install-tools.ps1"
    }
    return $candidate
}

function Stop-ProcessOnPort {
    param([int]$Port)
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($conn -and $conn.OwningProcess) {
            $owner = $conn.OwningProcess
            if (Get-Process -Id $owner -ErrorAction SilentlyContinue) {
                Write-Host "Stopping process on port $Port (PID $owner)..."
                Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue
                Start-Sleep -Milliseconds 300
            }
        }
    }
    catch {
        # Get-NetTCPConnection may be unavailable; PID file stop is still attempted.
    }
}

function Stop-StackProcess {
    param(
        [string]$Name,
        [string]$PidFile,
        [int]$Port = 0
    )
    if (Test-Path $PidFile) {
        $procId = Get-Content $PidFile -ErrorAction SilentlyContinue
        if ($procId -and (Get-Process -Id $procId -ErrorAction SilentlyContinue)) {
            Write-Host "Stopping $Name (PID $procId)..."
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 300
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
    if ($Port -gt 0) {
        Stop-ProcessOnPort -Port $Port
    }
}

function Start-StackProcess {
    param(
        [string]$Name,
        [string]$PidFile,
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory = $StackRoot,
        [hashtable]$Environment = @{}
    )
    Stop-StackProcess -Name $Name -PidFile $PidFile

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    if ($ArgumentList -and $ArgumentList.Count -gt 0) {
        $psi.Arguments = ($ArgumentList | ForEach-Object {
            if ($_ -match '\s') { '"' + $_ + '"' } else { $_ }
        }) -join ' '
    }
    foreach ($key in $Environment.Keys) {
        $psi.EnvironmentVariables[$key] = [string]$Environment[$key]
    }

    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.Id | Set-Content $PidFile
    return $proc.Id
}

function Sync-GrafanaDashboards {
    $source = Join-Path $StackRoot "grafana\dashboards"
    $target = Join-Path $StackDataDir "grafana\dashboards"
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    if (Test-Path $source) {
        Copy-Item (Join-Path $source "*.json") $target -Force
    }
}

function Apply-GrafanaBranding {
    $script = Join-Path $StackRoot "scripts\apply-grafana-branding.ps1"
    if (Test-Path $script) {
        & $script
    }
}

function Sync-NsePortalAssets {
    $src = Join-Path $StackRoot "grafana\branding\nse-logo.png"
    $destDir = Join-Path $StackRoot "nse-portal\assets"
    if (Test-Path $src) {
        New-Item -ItemType Directory -Force -Path $destDir | Out-Null
        Copy-Item $src (Join-Path $destDir "nse-logo.png") -Force
    }
}

function Start-NsePortal {
    $portalDir = Join-Path $StackRoot "nse-portal"
    if (-not (Test-Path $portalDir)) {
        Write-Host "NSE portal folder missing; skipping."
        return
    }
    Sync-NsePortalAssets
    $portalPid = Join-Path $StackPidDir "nse-portal.pid"
    $condaPython = Join-Path (Get-CondaPrefix) "python.exe"
    $serverScript = Join-Path $portalDir "server.py"
    Write-Host "Starting NSE portal on :3080 (Grafana proxy at /grafana/)..."
    Start-StackProcess `
        -Name "NSE Portal" `
        -PidFile $portalPid `
        -FilePath $condaPython `
        -ArgumentList @($serverScript) `
        -WorkingDirectory $portalDir
}

function Test-PrometheusMetrics {
    param([string]$Query = "sum(llm_requests_total)")
    try {
        $uri = "http://localhost:9090/api/v1/query?query=$([uri]::EscapeDataString($Query))"
        $result = Invoke-RestMethod -Uri $uri -TimeoutSec 5
        return (@($result.data.result).Count -gt 0)
    }
    catch {
        return $false
    }
}

function Invoke-PythonScript {
    param([string]$ScriptRelativePath)
    $scriptPath = Join-Path $StackRoot $ScriptRelativePath
    if (Initialize-Conda) {
        Invoke-Conda -CondaArgs @("run", "-n", $script:StackEnvName, "python", $scriptPath)
        return
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 $scriptPath
        if ($LASTEXITCODE -ne 0) { throw "Python script failed: $ScriptRelativePath" }
        return
    }
    throw "Neither conda nor py launcher found."
}
