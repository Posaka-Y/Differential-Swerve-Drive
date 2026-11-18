[CmdletBinding()]
param(
    [ValidateSet('slcan','gs_usb')][string]$Interface = 'slcan',
    [string]$Port,
    [string]$Serial,
    [double]$Seconds = 0,
    [switch]$NoGui
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$viewerPython = Join-Path $repoRoot '.local/firmware/can-viewer-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $viewerPython)) { throw 'Viewer Python environment is missing; see tools/odom/README.md.' }
$runName = 'can-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')
$viewerArgs = @('tools/odom/can_viewer.py','--interface',$Interface,'--output',('.local/firmware/can-view/' + $runName))
if ($Port) { $viewerArgs += @('--port',$Port) }
if ($Serial) { $viewerArgs += @('--serial',$Serial) }
if ($Seconds -gt 0) { $viewerArgs += @('--seconds',[string]$Seconds) }
if ($NoGui) { $viewerArgs += '--no-gui' }
Push-Location $repoRoot
try {
    & $viewerPython @viewerArgs
    if ($LASTEXITCODE -ne 0) { throw 'Viewer stopped with an error; inspect the new run summary.' }
} finally { Pop-Location }
