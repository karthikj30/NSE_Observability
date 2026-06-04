# Fire many Ollama requests in parallel (per project API key). Skips disabled keys (e.g. Project B).
param(
    [int]$CountPerKey = 5,
    [string]$Base = "http://localhost:8000"
)

$ErrorActionPreference = "Stop"

$keys = @(
    @{ api_key = "sk-tiny-A-1"; model = "tinyllama"; project = "Project A" },
    @{ api_key = "sk-tiny-B-2"; model = "tinyllama"; project = "Project B" },
    @{ api_key = "sk-phi3-C-1"; model = "phi3:mini"; project = "Project C" },
    @{ api_key = "sk-phi3-D-2"; model = "phi3:mini"; project = "Project D" }
)

function Test-Exporter {
    try {
        Invoke-RestMethod -Uri "$Base/health" -TimeoutSec 5 | Out-Null
        return $true
    }
    catch { return $false }
}

if (-not (Test-Exporter)) {
    Write-Host "Exporter not running. Start stack: .\scripts\start-stack.ps1"
    exit 1
}

$jobs = [System.Collections.Generic.List[object]]::new()
foreach ($item in $keys) {
    for ($i = 1; $i -le $CountPerKey; $i++) {
        $jobs.Add([pscustomobject]@{
            api_key = $item.api_key
            model   = $item.model
            project = $item.project
            n       = $i
        })
    }
}

Write-Host "Sending $($jobs.Count) requests ($CountPerKey per key) to $Base ..."
$ok = 0
$skip = 0
$fail = 0

$jobs | ForEach-Object -Parallel {
    $row = $_
    $base = $using:Base
    $headers = @{ "X-API-Key" = $row.api_key }
    $prompt = "Bulk test $($row.project) #$($row.n) at $(Get-Date -Format o)"
    $body = @{ model = $row.model; prompt = $prompt } | ConvertTo-Json -Compress
    try {
        $null = Invoke-RestMethod -Method Post -Uri "$base/generate" -Headers $headers `
            -ContentType "application/json" -Body $body -TimeoutSec 300
        [pscustomobject]@{ status = "ok"; project = $row.project; n = $row.n }
    }
    catch {
        $msg = $_.ErrorDetails.Message
        if (-not $msg) { $msg = $_.Exception.Message }
        if ($msg -match "disabled|403|401|invalid") {
            [pscustomobject]@{ status = "skip"; project = $row.project; n = $row.n; msg = $msg }
        }
        else {
            [pscustomobject]@{ status = "fail"; project = $row.project; n = $row.n; msg = $msg }
        }
    }
} -ThrottleLimit 4 | ForEach-Object {
    switch ($_.status) {
        "ok" { $ok++; Write-Host "  OK $($_.project) #$($_.n)" }
        "skip" { $skip++; Write-Host "  SKIP $($_.project) #$($_.n)" }
        default { $fail++; Write-Host "  FAIL $($_.project) #$($_.n): $($_.msg)" }
    }
}

Write-Host ""
Write-Host "Done: $ok ok, $skip skipped (disabled/invalid key), $fail failed."
Write-Host "Models tab (Grafana): http://localhost:3080 - hard refresh Ctrl+F5"
