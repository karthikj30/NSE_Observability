# Shared helpers for Podman Compose scripts (Windows).
$ErrorActionPreference = "Stop"

$script:PodmanRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$script:PodmanComposeFile = Join-Path $PodmanRoot "compose.yaml"

function Initialize-PodmanPath {
    $podmanDir = Join-Path $env:LOCALAPPDATA "Programs\Podman"
    if ((Test-Path (Join-Path $podmanDir "podman.exe")) -and ($env:Path -notlike "*$podmanDir*")) {
        $env:Path = "$podmanDir;$env:Path"
    }
}

function Require-Podman {
    Initialize-PodmanPath
    if (-not (Get-Command podman -ErrorAction SilentlyContinue)) {
        throw @"
Podman was not found on PATH.

Install Podman Desktop: https://podman-desktop.io/
Then open a new terminal and run this script again.
"@
    }
}

function Get-ComposeCommand {
    Initialize-PodmanPath
    # podman compose writes provider hints to stderr; do not treat that as failure.
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & podman compose version 2>&1 | Out-Null
    $ErrorActionPreference = $prevEap
    if ($LASTEXITCODE -eq 0) {
        return @("podman", "compose")
    }
    if (Get-Command podman-compose -ErrorAction SilentlyContinue) {
        return @("podman-compose")
    }
    throw "Neither 'podman compose' nor 'podman-compose' is available."
}

function Invoke-Compose {
    param(
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$ComposeArgs
    )
    $cmd = Get-ComposeCommand
    $envFile = Join-Path $PodmanRoot ".env"
    $allArgs = @("-f", $PodmanComposeFile) + $ComposeArgs
    if (Test-Path $envFile) {
        $allArgs = @("--env-file", $envFile) + $allArgs
    }
    Push-Location $PodmanRoot
    try {
        & $cmd[0] @($cmd[1..($cmd.Length - 1)]) @allArgs
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    finally {
        Pop-Location
    }
}

function Get-PodmanEnvValue {
    param(
        [Parameter(Mandatory = $true)][string]$Key,
        [Parameter(Mandatory = $true)][string]$DefaultValue
    )
    $envFile = Join-Path $PodmanRoot ".env"
    if (Test-Path $envFile) {
        foreach ($line in Get-Content $envFile) {
            if ($line -match "^\s*$([regex]::Escape($Key))=(.*)$") {
                return $Matches[1]
            }
        }
    }
    return $DefaultValue
}
