param([switch]$SpeedComparison, [switch]$CorrectionComparison, [string]$RunTag, [string]$StLinkSerial = $env:ODOM_STLINK_SERIAL)
$ErrorActionPreference = 'Stop'
$base = 'experiments/2026-11-19_swing'
if (-not $StLinkSerial) { throw 'Explicit -StLinkSerial or ODOM_STLINK_SERIAL required' }
$serial = $StLinkSerial
$trials = @(
    @{Name='i2-p4-v5'; Current=2; Kp=4; Inner=5},
    @{Name='i3-p4-v5'; Current=3; Kp=4; Inner=5},
    @{Name='i2-p8-v5'; Current=2; Kp=8; Inner=5},
    @{Name='i3-p8-v5'; Current=3; Kp=8; Inner=5},
    @{Name='i2-p8-v75'; Current=2; Kp=8; Inner=7.5},
    @{Name='i3-p8-v75'; Current=3; Kp=8; Inner=7.5}
)
$batch = 'cb01'
$vmax = .05
$controlAmax = .2
$speedLimit = .1
if ($SpeedComparison) {
    $batch = 'cb02'
    $vmax = .1
    $trials = @(
        @{Name='i3-p4-v5-fast'; Current=3; Kp=4; Inner=5},
        @{Name='i3-p8-v75-fast'; Current=3; Kp=8; Inner=7.5}
    )
}
if ($CorrectionComparison) {
    $batch = 'cb03'
    $controlAmax = .5
    $speedLimit = .15
    $trials = @(
        @{Name='i3-p8-v75-slow'; Current=3; Kp=8; Inner=7.5; Speed=.05},
        @{Name='i3-p8-v75-fast-01'; Current=3; Kp=8; Inner=7.5; Speed=.1},
        @{Name='i3-p8-v75-fast-02'; Current=3; Kp=8; Inner=7.5; Speed=.1}
    )
}
if ($RunTag) {
    if ($RunTag -notmatch '^[a-zA-Z0-9_-]+$') { throw 'RunTag must be a simple unique directory tag' }
    $batch = $RunTag
}
foreach ($trial in $trials) {
    if ($trial.ContainsKey('Speed')) { $vmax = $trial.Speed }
    $label = "$batch-$($trial.Name)"
    if (Test-Path "$base/raw/STOP_REQUESTED") { throw 'External stop latched' }
    Write-Output "START $label"
    & python tools/experiments/robstride_swing.py run --port COM13 --motor-id 1 --model rs-02 --ratio 1 --direction 1 --current-limit 2 --travel-deg 9 --vmax .05 --amax .1 --motor-speed-limit .1 --capture-hz 25 --origin-json "$base/config/fixture-zero-02.json" --return-only --return-speed .02 --execute --output "$base/raw/motor-home-$label"
    if ($LASTEXITCODE -ne 0) { throw 'Automatic home failed' }
    . ./firmware/scripts/swing-capture.ps1 start --serial $serial --hz 50 --seconds 30 --event-json "$base/config/start-$label.json"
    if ($LASTEXITCODE -ne 0) { throw 'Sensor start failed' }
    $motorResult = 1
    try {
        & python tools/experiments/robstride_cascade.py --port COM13 --motor-id 1 --origin-json "$base/config/fixture-zero-02.json" --current-limit $trial.Current --kp $trial.Kp --velocity-kp $trial.Inner --amplitude-deg 5 --travel-deg 7 --vmax $vmax --speed-limit $speedLimit --amax .2 --control-amax $controlAmax --execute --output "$base/raw/motor-$label"
        $motorResult = $LASTEXITCODE
    } finally {
        . ./firmware/scripts/swing-capture.ps1 stop --serial $serial
        if ($LASTEXITCODE -ne 0) { throw 'Sensor stop failed' }
        . ./firmware/scripts/swing-capture.ps1 fetch --serial $serial --output "$base/raw/sensor-$label"
        if ($LASTEXITCODE -ne 0) { throw 'Sensor fetch failed' }
    }
    & python tools/experiments/verify_motor_stop.py "$base/raw/motor-$label"
    if ($LASTEXITCODE -ne 0) { throw 'Motor stop/gain readback failed' }
    if ($motorResult -ne 0) { throw "Trial $label aborted; stopping batch" }
    & python "$base/analysis/robstride_ripple.py" "$base/raw/motor-$label" --sensor "$base/raw/sensor-$label" --output "$base/processed/ripple-$label.json"
    if ($LASTEXITCODE -ne 0) { throw 'Analysis failed' }
    Write-Output "COMPLETE $label"
}
# Leave the fixture at the saved mechanical zero with output disabled.
& python tools/experiments/robstride_swing.py run --port COM13 --motor-id 1 --model rs-02 --ratio 1 --direction 1 --current-limit 2 --travel-deg 9 --vmax .05 --amax .1 --motor-speed-limit .1 --capture-hz 25 --origin-json "$base/config/fixture-zero-02.json" --return-only --return-speed .02 --execute --output "$base/raw/motor-home-$batch-final"
if ($LASTEXITCODE -ne 0) { throw 'Final automatic home failed' }
& python tools/experiments/verify_motor_stop.py "$base/raw/motor-home-$batch-final"
if ($LASTEXITCODE -ne 0) { throw 'Final stop verification failed' }
