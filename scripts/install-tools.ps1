# Download portable Prometheus, Grafana, and Loki binaries (no Docker required).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

New-Item -ItemType Directory -Force -Path $StackToolsDir | Out-Null

function Remove-PathForce {
    param([string]$Path)
    if (Test-Path $Path) {
        Remove-Item $Path -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Expand-ZipArchive {
    param(
        [string]$ArchivePath,
        [string]$Destination
    )
    Remove-PathForce $Destination
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null

    # tar handles long paths better than Expand-Archive on Windows (Grafana zip is very deep).
    $tar = Get-Command tar -ErrorAction SilentlyContinue
    if ($tar) {
        Write-Host "  Extracting with tar..."
        & $tar.Source -xf $ArchivePath -C $Destination
        if ($LASTEXITCODE -eq 0) {
            return
        }
        Write-Host "  tar failed (exit $LASTEXITCODE), trying .NET extractor..."
        Remove-PathForce $Destination
        New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($ArchivePath, $Destination)
}

function Get-ShortExtractDir {
    param([string]$Label)
    # Keep extraction under TEMP with a short name to avoid MAX_PATH errors.
    return Join-Path $env:TEMP ("lm-" + $Label)
}

function Install-Prometheus {
    $destDir = Join-Path $StackToolsDir "prometheus-$($script:StackPrometheusVersion)"
    $binary = Join-Path $destDir "prometheus.exe"
    if (Test-Path $binary) {
        Write-Host "Prometheus already installed at $destDir"
        return
    }

    $zipName = "prometheus-$($script:StackPrometheusVersion).windows-amd64.zip"
    $zipPath = Join-Path $StackToolsDir $zipName
    $url = "https://github.com/prometheus/prometheus/releases/download/v$($script:StackPrometheusVersion)/$zipName"

    Write-Host "Downloading Prometheus $($script:StackPrometheusVersion)..."
    Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing

    $extractRoot = Get-ShortExtractDir "prom"
    Expand-ZipArchive -ArchivePath $zipPath -Destination $extractRoot

    $extracted = Get-ChildItem $extractRoot -Directory | Select-Object -First 1
    if (-not $extracted) {
        throw "Prometheus archive did not contain a folder."
    }
    Remove-PathForce $destDir
    Move-Item $extracted.FullName $destDir -Force
    Remove-PathForce $extractRoot
    Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
    Write-Host "Prometheus installed: $binary"
}

function Install-Grafana {
    $destDir = Join-Path $StackToolsDir "grafana-$($script:StackGrafanaVersion)"
    $server = Join-Path $destDir "bin\grafana-server.exe"
    if (Test-Path $server) {
        Write-Host "Grafana already installed at $destDir"
        return
    }

    # Remove broken partial installs from earlier failed Expand-Archive runs.
    Remove-PathForce (Join-Path $StackToolsDir "_extract-grafana")
    Get-ChildItem $StackToolsDir -Directory -Filter "grafana-*" -ErrorAction SilentlyContinue |
        Where-Object { -not (Test-Path (Join-Path $_.FullName "bin\grafana-server.exe")) } |
        ForEach-Object { Remove-PathForce $_.FullName }

    $zipName = "grafana-$($script:StackGrafanaVersion).windows-amd64.zip"
    $zipPath = Join-Path $StackToolsDir $zipName
    $url = "https://dl.grafana.com/oss/release/$zipName"

    Write-Host "Downloading Grafana $($script:StackGrafanaVersion)..."
    if (-not (Test-Path $zipPath)) {
        Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing
    }

    $extractRoot = Get-ShortExtractDir "graf"
    Expand-ZipArchive -ArchivePath $zipPath -Destination $extractRoot

    $extracted = Get-ChildItem $extractRoot -Directory | Select-Object -First 1
    if (-not $extracted) {
        throw "Grafana archive did not contain a folder."
    }
    if (-not (Test-Path (Join-Path $extracted.FullName "bin\grafana-server.exe"))) {
        $serverFound = Get-ChildItem $extractRoot -Recurse -Filter "grafana-server.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $serverFound) {
            throw "grafana-server.exe not found after extraction."
        }
        $extracted = $serverFound.Directory.Parent
    }

    Remove-PathForce $destDir
    Move-Item $extracted.FullName $destDir -Force
    Remove-PathForce $extractRoot
    Write-Host "Grafana installed: $server"
}

function Install-Loki {
    $lokiDir = Join-Path $StackToolsDir "loki"
    $lokiExe = Join-Path $lokiDir "loki.exe"
    if (Test-Path $lokiExe) {
        Write-Host "Loki already installed at $lokiExe"
        return
    }

    New-Item -ItemType Directory -Force -Path $lokiDir | Out-Null
    $zipName = "loki-windows-amd64.exe.zip"
    $zipPath = Join-Path $StackToolsDir $zipName
    $url = "https://github.com/grafana/loki/releases/download/v$($script:StackLokiVersion)/$zipName"

    Write-Host "Downloading Loki $($script:StackLokiVersion)..."
    Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing

    $extractRoot = Get-ShortExtractDir "loki"
    Expand-ZipArchive -ArchivePath $zipPath -Destination $extractRoot

    foreach ($name in @("loki-windows-amd64.exe", "loki.exe")) {
        $binary = Get-ChildItem $extractRoot -Recurse -Filter $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($binary) { break }
    }
    if (-not $binary) {
        throw "Loki executable not found in archive."
    }

    Copy-Item $binary.FullName $lokiExe -Force
    Remove-PathForce $extractRoot
    Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
    Write-Host "Loki installed: $lokiExe"
}

Install-Prometheus
Install-Grafana
Install-Loki
Write-Host ""
Write-Host "Tools ready under $StackToolsDir"
