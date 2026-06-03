# Copy NSE branding assets into the portable Grafana install (OSS PoC).
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib\stack.ps1")

$brandingDir = Join-Path $StackRoot "grafana\branding"
if (-not (Test-Path $brandingDir)) {
    throw "Missing branding folder: $brandingDir"
}

$grafana = Get-GrafanaServer
$imgDir = Join-Path $grafana.Home "public\img"
$publicDir = Join-Path $grafana.Home "public"

New-Item -ItemType Directory -Force -Path $imgDir | Out-Null

$nsePng = Join-Path $brandingDir "nse-logo.png"
if (Test-Path $nsePng) {
    Copy-Item $nsePng (Join-Path $imgDir "nse-logo.png") -Force
    Copy-Item $nsePng (Join-Path $imgDir "fav32.png") -Force
    Write-Host "Branding: nse-logo.png -> public/img/nse-logo.png, fav32.png"
    $menuLogo = Join-Path $brandingDir "grafana_menu_logo.svg"
    if (Test-Path $menuLogo) {
        Copy-Item $menuLogo (Join-Path $imgDir "grafana_icon.svg") -Force
        Copy-Item $menuLogo (Join-Path $imgDir "grafana_mask_icon.svg") -Force
        Write-Host "Branding: grafana_menu_logo.svg -> grafana_icon.svg (uses nse-logo.png)"
    }
}
else {
    $assets = @(
        @{ Source = "nse-icon.svg"; Targets = @("grafana_icon.svg", "grafana_mask_icon.svg") },
        @{ Source = "nse-logo.svg"; Targets = @("nse_logo.svg") }
    )
    foreach ($asset in $assets) {
        $src = Join-Path $brandingDir $asset.Source
        if (-not (Test-Path $src)) {
            throw "Missing branding asset: $src"
        }
        foreach ($target in $asset.Targets) {
            Copy-Item $src (Join-Path $imgDir $target) -Force
            Write-Host "Branding: $($asset.Source) -> public/img/$target"
        }
    }
}

$cssSrc = Join-Path $brandingDir "nse-custom.css"
$cssDest = Join-Path $publicDir "nse-branding.css"
Copy-Item $cssSrc $cssDest -Force
Write-Host "Branding: nse-custom.css -> public/nse-branding.css"

# Inject stylesheet link into index.html (idempotent)
$indexPath = Join-Path $publicDir "views\index.html"
if (-not (Test-Path $indexPath)) {
    $indexPath = Join-Path $publicDir "index.html"
}
if (Test-Path $indexPath) {
    $html = Get-Content $indexPath -Raw
    $link = '<link rel="stylesheet" href="../nse-branding.css" />'
    if ($html -notmatch 'nse-branding\.css') {
        $html = $html -replace '</head>', "  $link`n</head>"
        Set-Content -Path $indexPath -Value $html -NoNewline
        Write-Host "Injected NSE stylesheet into $(Split-Path $indexPath -Leaf)"
    }
}

Write-Host "NSE Grafana branding applied."
