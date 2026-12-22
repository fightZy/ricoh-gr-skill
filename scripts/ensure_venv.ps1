<#
.SYNOPSIS
Ensure a dedicated Python venv with `bleak` (and WinRT bindings on Windows) exists
for the ricoh-gr skill, and print the python.exe path on stdout.
#>
param(
    [string]$VenvDir = "$env:LOCALAPPDATA\ricoh-gr-skill\venv"
)

$pyExe = Join-Path $VenvDir "Scripts\python.exe"
$pipExe = Join-Path $VenvDir "Scripts\pip.exe"

if (-not (Test-Path $pyExe)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $VenvDir -Parent) | Out-Null
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        & py -m venv $VenvDir *>$null
    } else {
        & python -m venv $VenvDir *>$null
    }
    if (-not (Test-Path $pyExe)) {
        throw "Failed to create Python venv at $VenvDir"
    }
}

$check = & $pyExe -c "import bleak, winrt.windows.devices.bluetooth; print('OK')" 2>$null
if ($LASTEXITCODE -ne 0 -or $check -ne "OK") {
    & $pipExe install -q --disable-pip-version-check bleak *>$null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install bleak in $VenvDir"
    }
}

Write-Output $pyExe
