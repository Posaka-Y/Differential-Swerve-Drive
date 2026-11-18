# Usage from repo root: .\firmware\scripts\swing-capture.ps1 info --serial <ST-Link SN>
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolchain.ps1')
& python (Join-Path $PSScriptRoot 'swing-capture.py') @args
if ($LASTEXITCODE -ne 0) { throw 'Swing capture failed' }
