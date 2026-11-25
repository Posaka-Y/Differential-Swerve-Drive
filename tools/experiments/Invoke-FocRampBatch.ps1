[CmdletBinding(DefaultParameterSetName = 'ReadStatus')]
param(
  [Parameter(Mandatory, ParameterSetName = 'RunBatch')][switch]$RunBatch,
  [Parameter(Mandatory, ParameterSetName = 'Plan')][switch]$Plan,
  [Parameter(Mandatory, ParameterSetName = 'Score')][string]$ScoreCsv,
  [Parameter(ParameterSetName = 'RunBatch')][string]$ResumeScores,
  [Parameter(ParameterSetName = 'RunBatch')][string]$OutputDirectory = $PSScriptRoot,
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'ReadStatus')][string]$PortName = 'COM15',
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')][switch]$ObserverSweep,
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')][switch]$KeSweep,
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')]
  [ValidateRange(0.100,0.300)][double[]]$KeCandidates = @(0.140,0.177,0.220),
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')]
  [ValidateRange(1300,1700)][int[]]$RampDurationsMs = @(1450,1500,1550,1600,1650,1700),
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')]
  [ValidateRange(1,10)][int]$Repeats = 2,
  [Parameter(ParameterSetName = 'RunBatch')]
  [Parameter(ParameterSetName = 'Plan')]
  [ValidateRange(3,60)][int]$CooldownSeconds = 3
)
$ErrorActionPreference = 'Stop'

function New-EscHeader([uint32]$value) {
  $table = @(0,7,14,9,11,12,5,2,1,6,15,8,10,13,4,3)
  $crc = 0
  for ($shift = 0; $shift -lt 28; $shift += 4) { $crc = $table[($crc -bxor (($value -shr $shift) -band 15))] }
  [BitConverter]::GetBytes([uint32]($value -bor ([uint32]$crc -shl 28)))
}
function Read-EscBytes($port,[int]$count) {
  $buffer = [byte[]]::new($count)
  for ($offset = 0; $offset -lt $count;) { $offset += $port.Read($buffer,$offset,$count-$offset) }
  return ,$buffer
}
function Invoke-EscFrame($port,[uint32]$code,[byte[]]$payload = @()) {
  $header = [byte[]](New-EscHeader ($code -bor ($payload.Length -shl 4)))
  $port.Write($header,0,4)
  if ($payload.Length) { Start-Sleep -Milliseconds 4; $port.Write($payload,0,$payload.Length) }
  $response = Read-EscBytes $port 4
  $word = [BitConverter]::ToUInt32($response,0)
  $expected = [byte[]](New-EscHeader ($word -band 0x0fffffff))
  if ([BitConverter]::ToUInt32($expected,0) -ne $word) { throw 'Invalid ASPEP CRC' }
  if ($payload.Length -eq 0) {
    if (($word -band 15) -ne ($code -band 15)) { throw ('Unexpected ASPEP reply 0x{0:X8}' -f $word) }
    return
  }
  if (($word -band 15) -ne 10) { throw ('Unexpected ASPEP data reply 0x{0:X8}' -f $word) }
  return ,(Read-EscBytes $port (($word -shr 4) -band 8191))
}

function Open-EscLink($port) {
  $port.Open()
  $port.DiscardInBuffer()
  Invoke-EscFrame $port 0x001c705
  Invoke-EscFrame $port 0x001c705
  Invoke-EscFrame $port 0x1006
}
function Read-FocStatus($port) {
  $response = Invoke-EscFrame $port 9 ([byte[]](0x11,0,0x49,0,0x91,5,0x19,0,0x59,0,0xd1,0x05,0xd1,0x07,0x11,0x08,0xd1,0x08,0x11,0x09,0x91,0x0b,0x99,0))
  if ($response.Length -ne 28 -or $response[27] -ne 0) { throw ('Invalid FOC status ' + [BitConverter]::ToString($response)) }
  [pscustomobject]@{ state = $response[0]; bus = [BitConverter]::ToUInt16($response,1); faults = [BitConverter]::ToUInt32($response,3); speed_rpm = [BitConverter]::ToInt32($response,7); board_temp_c = [BitConverter]::ToInt16($response,11); phase_a_ma=[math]::Round([BitConverter]::ToInt16($response,13)*3300/(65536*0.003*9.14)); phase_b_ma=[math]::Round([BitConverter]::ToInt16($response,15)*3300/(65536*0.003*9.14)); iq_ma=[math]::Round([BitConverter]::ToInt16($response,17)*3300/(65536*0.003*9.14)); id_ma=[math]::Round([BitConverter]::ToInt16($response,19)*3300/(65536*0.003*9.14)); observer_rpm=[BitConverter]::ToInt16($response,21)*6; reference_rpm=[BitConverter]::ToInt32($response,23) }
}


function Read-FocRevUp($port) {
  $reply = Invoke-EscFrame $port 9 ([byte[]](0x11,0,0x29,0x02))
  if ($reply.Length -ne 43 -or [BitConverter]::ToUInt16($reply,0) -ne 40 -or $reply[42] -ne 0) {
    throw ('Invalid rev-up readback ' + [BitConverter]::ToString($reply))
  }
  return ,$reply
}

function Invoke-FocDebug([switch]$Reset, [ValidateRange(0,16)][int]$ObserverChecks, [int]$ExpectedObserverChecks = 2, [switch]$UsbOnly, [ValidateRange(-1,32767)][int]$ObserverC3 = -1) {
  $steps = 'gdb port disabled; tcl port disabled; telnet port disabled; init; set moe [expr {([mrw 0x40012c44] >> 15)&1}]; set a [mrw 0x20000384]; set c [mrw 0x20000380]; set v [expr {(($a >> 16)&65535)*(($c >> 16)&65535)*1000/65536}]; echo [format {FOC bus_mv=%d moe=%d} $v $moe]; if {$moe != 0} {error {PWM outputs still enabled}}'
  if ($Reset) {
    $steps += '; if {$v < 11000 || $v > 12700} {error {Expected 12 V before reset}}; reset run; sleep 350'
  }
  if ($ObserverChecks -or $ObserverC3 -ge 0) {
    if ($UsbOnly) { $steps += '; if {$v > 6000} {error {Expected USB-only power}}' }
    else { $steps += '; if {$v < 11000 || $v > 12700} {error {Expected 12 V while configuring observer}}' }
  }
  if ($ObserverChecks) {
    # BG431_QF1611_foc.elf: STO_PLL_M1 + 0x116, next to the speed band and minimum speed.
    $observerSteps = @'
; set lo [mrw 0x20000184]; set hi [mrw 0x20000188]; if {$lo != 0x0f110020 || $hi != (0x40000085 | (@EXPECTED@ << 16))} {error {Unexpected observer layout or baseline}}; mwb 0x2000018a @VALUE@; if {[mrw 0x20000188] != (0x40000085 | (@VALUE@ << 16)) || [mrw 0x20000184] != $lo} {error {Observer setting readback mismatch}}; echo {Observer checks=@VALUE@}
'@
    $steps += $observerSteps.Replace('@EXPECTED@',"$ExpectedObserverChecks").Replace('@VALUE@',"$ObserverChecks")
  }
  if ($ObserverC3 -ge 0) {
    # BG431_QF1611_foc.elf: signed hC3 at STO_PLL_M1 + 0x24. Check C1, C2 and C4.
    $c3Steps = @'
; if {[mrw 0x20000094] != 0xb80a1f40 || [mrw 0x20000098] != 0x4ee50000} {error {Unexpected C3 layout or baseline}}; mwh 0x20000098 @VALUE@; if {[mrw 0x20000098] != (0x4ee50000 | @VALUE@)} {error {C3 readback mismatch}}; echo {Observer C3=@VALUE@}
'@
    $steps += $c3Steps.Replace('@VALUE@',"$ObserverC3")
  }
  $debugOutput = & (Get-Command openocd).Source -f interface/stlink.cfg -f target/stm32g4x.cfg -c ($steps + '; shutdown') 2>&1
  $debugExit = $LASTEXITCODE
  $debugReport = @($debugOutput | Where-Object { $_.ToString().StartsWith('FOC bus_mv=') })
  if ($debugExit -ne 0 -or $debugReport.Count -ne 1 -or $debugReport[0].ToString() -notmatch 'moe=0$') {
    throw ($debugOutput -join [Environment]::NewLine)
  }
  Write-Host $debugReport[0]
  if ($ObserverChecks) {
    $observerReport = @($debugOutput | Where-Object { $_.ToString() -eq "Observer checks=$ObserverChecks" })
    if ($observerReport.Count -ne 1) { throw 'Observer setting not confirmed' }
    Write-Host $observerReport[0]
  }
  if ($ObserverC3 -ge 0) {
    $c3Report = @($debugOutput | Where-Object { $_.ToString() -eq "Observer C3=$ObserverC3" })
    if ($c3Report.Count -ne 1) { throw 'C3 setting not confirmed' }
    Write-Host $c3Report[0]
  }
}

function Confirm-FocReply($reply, [string]$operation) {
  if ($reply.Length -ne 1 -or $reply[0] -ne 0) {
    throw ($operation + ' rejected: ' + [BitConverter]::ToString($reply))
  }
}

function Get-FocFaultCode([uint32]$packedFaults) {
  ($packedFaults -bor ($packedFaults -shr 16)) -band 0xffff
}

function Measure-FocRun($samples, [string]$path, [int]$rampMs, [int]$trialNumber, [int]$observerChecks, [double]$ke = 0.177, [int]$observerC3 = 0) {
  if (!$samples.Count) { throw 'No telemetry samples to score' }
  $running = @($samples | Where-Object { [int]$_.state -eq 6 -and [int]$_.faults -eq 0 })
  $lateStart = @($samples | Where-Object { [int]$_.state -eq 4 -and [Math]::Abs([int]$_.speed_rpm) -ge 800 })
  $agreement = 0.0
  $matchedPct = 0.0
  if ($lateStart.Count) {
    $matched = 0
    foreach ($sample in $lateStart) {
      $observer = [int]$sample.observer_rpm
      $forced = [int]$sample.speed_rpm
      if ([Math]::Sign($observer) -ne [Math]::Sign($forced)) { continue }
      $errorRatio = [Math]::Abs($observer - $forced) / [Math]::Abs($forced)
      $agreement += 1 / (1 + 2 * $errorRatio)
      if ($errorRatio -le 0.25) { $matched++ }
    }
    $agreement /= $lateStart.Count
    $matchedPct = 100 * $matched / $lateStart.Count
  }
  $last = $samples[$samples.Count - 1]
  $faultCode = Get-FocFaultCode $last.faults
  # This firmware raises MC_SPEED_FDBK only in RUN. UART polling can miss a brief handoff.
  $feedbackFaultInRun = $faultCode -eq 0x20
  $closedLoopReached = $running.Count -gt 0 -or $feedbackFaultInRun
  $closedLoopAtEnd = [int]$last.state -eq 6 -and [int]$last.faults -eq 0
  $runMs = 0
  if ($running.Count) {
    $runMs = [int]$running[-1].elapsed_ms - [int]$running[0].elapsed_ms
  }
  $score = 40 * $agreement
  if ($closedLoopAtEnd) {
    $score = 50 + 50 * [Math]::Min($runMs / 5000, 1)
  } elseif ($closedLoopReached) {
    $score = 45
  }
  [pscustomobject]@{
    trial = $trialNumber
    ramp_ms = $rampMs
    observer_checks = $observerChecks
    ke_line_rms_v_per_krpm = $ke
    observer_c3 = $observerC3
    score = [Math]::Round($score, 2)
    closed_loop_reached = $closedLoopReached
    closed_loop_at_end = $closedLoopAtEnd
    sampled_fault_free_run_ms = $runMs
    run_samples = $running.Count
    late_start_samples = $lateStart.Count
    observer_within_25_pct = [Math]::Round($matchedPct, 1)
    final_fault = [uint32]$last.faults
    fault_code = $faultCode
    speed_feedback_fault_in_run = $feedbackFaultInRun
    phase_peak_ma = ($samples | ForEach-Object {
      [Math]::Max([Math]::Abs([int]$_.phase_a_ma), [Math]::Abs([int]$_.phase_b_ma))
    } | Measure-Object -Maximum).Maximum
    log = $path
  }
}

function Get-FocRampRanking($scores) {
  $scores | Group-Object ramp_ms,observer_checks,observer_c3 | ForEach-Object {
    $trials = $_.Group
    $reached = @($trials | Where-Object closed_loop_reached).Count
    $held = @($trials | Where-Object closed_loop_at_end).Count
    $ordered = @($trials.score | Sort-Object)
    $lowerMiddle = [int][Math]::Floor(($ordered.Count - 1) / 2)
    $upperMiddle = [int][Math]::Ceiling(($ordered.Count - 1) / 2)
    [pscustomobject]@{
      ramp_ms = $trials[0].ramp_ms
      observer_checks = $trials[0].observer_checks
      ke_line_rms_v_per_krpm = $trials[0].ke_line_rms_v_per_krpm
      observer_c3 = $trials[0].observer_c3
      trials = $trials.Count
      closed_loop_reached_trials = $reached
      closed_loop_at_end_trials = $held
      closed_loop_reached_pct = [Math]::Round(100 * $reached / $trials.Count, 1)
      closed_loop_at_end_pct = [Math]::Round(100 * $held / $trials.Count, 1)
      median_score = [Math]::Round(($ordered[$lowerMiddle] + $ordered[$upperMiddle]) / 2, 2)
      best_sampled_fault_free_run_ms = ($trials | Measure-Object sampled_fault_free_run_ms -Maximum).Maximum
    }
  } | Sort-Object -Property @{Expression='closed_loop_at_end_pct';Descending=$true}, @{Expression='closed_loop_reached_pct';Descending=$true}, @{Expression='median_score';Descending=$true}, ramp_ms,observer_checks,observer_c3
}

if ($ScoreCsv) {
  Measure-FocRun @(Import-Csv -LiteralPath $ScoreCsv) $ScoreCsv 0 | ConvertTo-Json -Compress
  return
}

if ($RunBatch -or $Plan) {
  if ($ObserverSweep -and $KeSweep) { throw 'Select one sweep mode' }
  if (!$KeSweep -and $PSBoundParameters.ContainsKey('KeCandidates')) { throw 'Ke candidates require Ke sweep mode' }
  if ($ObserverSweep -and $PSBoundParameters.ContainsKey('RampDurationsMs')) {
    throw 'Observer sweep fixes the ramp at 1600 ms'
  }
  if ($ObserverSweep -and !$PSBoundParameters.ContainsKey('Repeats')) { $Repeats = 3 }
  if ($KeSweep -and !$PSBoundParameters.ContainsKey('RampDurationsMs')) { $RampDurationsMs = @(1500,1575,1600) }
  $baseTrials = @(
    if ($ObserverSweep) {
      foreach ($count in @(2,4,8,16)) {
        [pscustomobject]@{ ramp_ms=1600; observer_checks=$count; ke_line_rms_v_per_krpm=0.177; observer_c3=0 }
      }
    } else {
      foreach ($rampMs in ($RampDurationsMs | Sort-Object -Unique)) {
        [pscustomobject]@{ ramp_ms=$rampMs; observer_checks=2; ke_line_rms_v_per_krpm=0.177; observer_c3=0 }
        if ($KeSweep) {
          # MCSDK's C3 formula, retaining fractional MAX_BEMF_VOLTAGE until C3 is stored.
          $maxCurrent = 3.3 / (2 * 0.003 * 9.14)
          $usedCoefficients = [Collections.Generic.HashSet[int]]::new()
          foreach ($keCandidate in ($KeCandidates | Sort-Object -Unique)) {
            $maxBemf = 5000 * 1.2 * $keCandidate * 1.4142 / (1000 * 1.732)
            $coefficient = [int][Math]::Truncate(16384 * $maxBemf / (0.000016 * $maxCurrent * 16000))
            if (!$usedCoefficients.Add($coefficient)) { throw 'Ke candidates resolve to the same C3 coefficient' }
            [pscustomobject]@{ ramp_ms=$rampMs; observer_checks=2; ke_line_rms_v_per_krpm=$keCandidate; observer_c3=$coefficient }
          }
        }
      }
    }
  )
  $trialPlan = @(
    for ($pass = 1; $pass -le $Repeats; $pass++) {
      # Alternate the order to reduce bias from temperature and elapsed bench time.
      if ($pass % 2 -eq 0) { $baseTrials | Sort-Object ramp_ms,observer_checks,observer_c3 -Descending }
      else { $baseTrials }
    }
  )
  if (!$trialPlan.Count) { throw 'Select at least one ramp duration' }
  if ($Plan) {
    [pscustomobject]@{ trial_count = $trialPlan.Count; trials = $trialPlan; cooldown_s = $CooldownSeconds; max_run_s = 5 } | ConvertTo-Json -Compress
    return
  }
}

$openPort = { $port = [IO.Ports.SerialPort]::new($PortName, 1843200); $port.ReadTimeout = 400; $port.WriteTimeout = 400; $port }
if (!$RunBatch) {
  Invoke-FocDebug
  $port = & $openPort
  try {
    Open-EscLink $port
    Read-FocStatus $port | ConvertTo-Json -Compress
    $ramp = Read-FocRevUp $port
    for ($phase = 0; $phase -lt 5; $phase++) {
      $offset = 2 + 8 * $phase
      'phase {0}: {1} rpm, current ticks {2}, {3} ms' -f ($phase + 1), [BitConverter]::ToInt32($ramp,$offset), [BitConverter]::ToUInt16($ramp,$offset + 4), [BitConverter]::ToUInt16($ramp,$offset + 6)
    }
  } finally { $port.Dispose() }
  return
}

$logStamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$scores = [Collections.Generic.List[object]]::new()
if ($ResumeScores) {
  $resumeFile = Get-Item -LiteralPath $ResumeScores
  $resumeName = [regex]::Match($resumeFile.Name, '^foc-batch-(\d{8}-\d{6}-\d{3})-scores\.csv$')
  if (!$resumeName.Success) { throw 'Resume requires an existing batch scores CSV' }
  $logStamp = $resumeName.Groups[1].Value
  $OutputDirectory = $resumeFile.DirectoryName
  foreach ($prior in (Import-Csv -LiteralPath $resumeFile.FullName)) {
    $savedTrial = $scores.Count + 1
    if ($savedTrial -gt $trialPlan.Count -or [int]$prior.trial -ne $savedTrial -or
        [int]$prior.ramp_ms -ne $trialPlan[$savedTrial - 1].ramp_ms -or
        [int]$prior.observer_checks -ne $trialPlan[$savedTrial - 1].observer_checks -or
        [int]$prior.observer_c3 -ne $trialPlan[$savedTrial - 1].observer_c3) {
      throw "Saved trial $savedTrial does not match the current plan"
    }
    $priorLog = Join-Path $OutputDirectory (Split-Path -Leaf $prior.log)
    $priorSamples = @(Import-Csv -LiteralPath $priorLog)
    $priorScore = Measure-FocRun $priorSamples $priorLog ([int]$prior.ramp_ms) $savedTrial ([int]$prior.observer_checks) $trialPlan[$savedTrial - 1].ke_line_rms_v_per_krpm ([int]$prior.observer_c3)
    if ($priorScore.fault_code -notin @(0,0x10,0x20) -or
        $priorSamples[-1].bus -notin @(11,12) -or $priorSamples[-1].board_temp_c -gt 40) {
      throw "Saved trial $savedTrial is incomplete or has an unexpected fault"
    }
    $scores.Add($priorScore)
  }
}
if (!(Test-Path -LiteralPath $OutputDirectory -PathType Container)) {
  throw 'Log output directory must already exist'
}
$OutputDirectory = (Get-Item -LiteralPath $OutputDirectory).FullName
$summaryPath = Join-Path $OutputDirectory "foc-batch-$logStamp-scores.csv"
$rankingPath = Join-Path $OutputDirectory "foc-batch-$logStamp-ranking.csv"
for ($trial = $scores.Count + 1; $trial -le $trialPlan.Count; $trial++) {
  if ($trial -gt 1) { Start-Sleep -Seconds $CooldownSeconds }
  $initialRampMs = $trialPlan[$trial - 1].ramp_ms
  $observerChecks = $trialPlan[$trial - 1].observer_checks
  $ke = $trialPlan[$trial - 1].ke_line_rms_v_per_krpm
  $observerC3 = $trialPlan[$trial - 1].observer_c3
  Invoke-FocDebug -Reset
  $port = & $openPort
  $issued = $false
  $samples = [Collections.Generic.List[object]]::new()
  $timer = [Diagnostics.Stopwatch]::new()
  $logPath = Join-Path $OutputDirectory ('foc-batch-{0}-trial-{1:D2}-ramp-{2}ms-obs-{3}-c3-{4}.csv' -f $logStamp,$trial,$initialRampMs,$observerChecks,$observerC3)
  try {
    Open-EscLink $port
    $before = Read-FocStatus $port
    if ($before.bus -in @(11,12) -and $before.state -eq 11 -and $before.faults -eq 4) {
      Confirm-FocReply (Invoke-EscFrame $port 9 ([byte[]](0x39,0))) 'Undervoltage acknowledgement'
      Start-Sleep -Milliseconds 100
      $before = Read-FocStatus $port
    }
    if ($before.bus -notin @(11,12) -or $before.state -ne 0 -or $before.faults -ne 0 -or $before.speed_rpm -ne 0 -or $before.reference_rpm -ne -1098 -or $before.board_temp_c -gt 40) {
      throw ('Start conditions not met: ' + ($before | ConvertTo-Json -Compress))
    }
    $ramp = Read-FocRevUp $port
    $expectedRpm = @(0,246,996,996,996)
    $expectedMs = @(1000,1300,1700,500,0)
    for ($phase = 0; $phase -lt 5; $phase++) {
      $offset = 2 + 8 * $phase
      if ([BitConverter]::ToInt32($ramp,$offset) -ne $expectedRpm[$phase] -or [BitConverter]::ToUInt16($ramp,$offset + 4) -ne 244 -or [BitConverter]::ToUInt16($ramp,$offset + 6) -ne $expectedMs[$phase]) {
        throw "Unexpected factory ramp in phase $($phase + 1)"
      }
    }
    [BitConverter]::GetBytes([uint16]$initialRampMs).CopyTo($ramp,16)
    $write = [byte[]](([byte[]](0x09,0,0x29,0x02)) + $ramp[0..41])
    Confirm-FocReply (Invoke-EscFrame $port 9 $write) 'Ramp write'
    $readback = Read-FocRevUp $port
    if ([BitConverter]::ToString($readback) -ne [BitConverter]::ToString($ramp)) { throw 'Ramp readback mismatch' }
    if ($ObserverSweep) { Invoke-FocDebug -ObserverChecks $observerChecks }
    if ($KeSweep) { Invoke-FocDebug -ObserverC3 $observerC3 }

    Write-Host "START $trial/$($trialPlan.Count) initial ramp ${initialRampMs} ms, observer checks $observerChecks, C3 $observerC3"
    $issued = $true
    $timer.Start()
    Confirm-FocReply (Invoke-EscFrame $port 9 ([byte[]](0x19,0))) 'Start'
    do {
      $status = Read-FocStatus $port
      $status | Add-Member -NotePropertyName elapsed_ms -NotePropertyValue $timer.ElapsedMilliseconds
      $samples.Add($status)
      if ($status.faults -ne 0 -or $status.bus -notin @(11,12) -or $status.board_temp_c -gt 40) { break }
      if ($timer.ElapsedMilliseconds -lt 3000) { Start-Sleep -Milliseconds 20 }
    } while ($timer.ElapsedMilliseconds -lt 4950)
  } finally {
    try {
      if ($issued) {
        try {
          Confirm-FocReply (Invoke-EscFrame $port 9 ([byte[]](0x21,0))) 'Stop'
          Start-Sleep -Milliseconds 500
        } finally {
          try { Invoke-FocDebug }
          finally { if ($samples.Count) { $samples | Export-Csv -LiteralPath $logPath } }
        }
      }
    } finally { $port.Dispose() }
  }
  $last = $samples[$samples.Count - 1]
  $result = Measure-FocRun $samples $logPath $initialRampMs $trial $observerChecks $ke $observerC3
  if ($result.fault_code -notin @(0,0x10,0x20) -or $last.bus -notin @(11,12) -or $last.board_temp_c -gt 40) {
    throw ('Trial {0} excluded: bus={1} V, board={2} C, fault=0x{3:X4}. Raw log: {4}' -f $trial,$last.bus,$last.board_temp_c,$result.fault_code,$logPath)
  }
  $scores.Add($result)
  $scores | Export-Csv -LiteralPath $summaryPath
  Get-FocRampRanking $scores | Export-Csv -LiteralPath $rankingPath
  Write-Host ('RESULT ' + ($result | ConvertTo-Json -Compress))
}
Write-Host "Scores $summaryPath"
Write-Host "Ranking $rankingPath"
