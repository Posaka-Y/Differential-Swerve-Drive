"""Dry-run by default. Execute ordered conditions with per-set MCU recording.

No motor commands are sent unless --execute is explicitly supplied. Execution
never treats a calculated reference as hardware qualification or calibration.
"""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from swing_profiles import leg_spec,smooth_trajectory,continuous_trajectory
import math
import hashlib
import os

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'experiments/2026-11-19_swing'
MANIFEST=BASE/'config/experiment-conditions-20261118.json'


def expanded_conditions(manifest, selected, completed=()):
    known={r['id']:r for r in manifest['conditions']}
    if any(i not in known for i in selected):raise ValueError('Unknown condition')
    seen=set(completed)
    result=[]
    for key in selected:
        row=dict(manifest['common'],**known[key])
        prerequisite=row.get('prerequisite')
        if prerequisite and prerequisite not in seen:
            raise ValueError(f'{key} requires {prerequisite} earlier in the same batch')
        if 'static_seconds' not in row:
            continuous=row.get('profile')=='continuous-sweep'
            spec=leg_spec(math.radians(row['amplitude_deg'])*(2 if continuous else 1),row['vmax'],row['amax'])
            duration=len((continuous_trajectory if continuous else smooth_trajectory)(math.radians(row['amplitude_deg']),row['vmax'],row['amax']))/50
            if duration>row['capture_seconds']-3:raise ValueError('MCU capture too short')
            if not spec['requested_speed_reachable']:raise ValueError('Requested speed unreachable')
            row.update(reference_duration_s=duration,reference_leg=spec)
        result.append(row);seen.add(key)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--manifest',type=Path,default=MANIFEST,help='Trial conditions and geometry; default is preserved 480mm plan')
    ap.add_argument('--conditions',nargs='+',help='Default: all conditions in manifest order')
    ap.add_argument('--execute',action='store_true')
    ap.add_argument('--serial',default=os.environ.get('ODOM_STLINK_SERIAL'),help='Explicit local ST-Link serial or ODOM_STLINK_SERIAL; required for hardware execution')
    ap.add_argument('--tag',help='Unique output tag, required for execution')
    ap.add_argument('--plan-output',type=Path)
    ap.add_argument('--reuse-static-tag',help='Reuse a prior valid stationary S0 capture from unchanged geometry')
    ap.add_argument('--reuse-static-condition',choices=['S0','S1'],default='S0')
    ap.add_argument('--reuse-qualification-tag',nargs='+',help='Reuse completed Q1/Q2/Q3/B commissioning with identical geometry/settings; all repeats required')
    args=ap.parse_args()
    manifest=json.loads(args.manifest.read_text())
    selected=args.conditions or [r['id'] for r in manifest['conditions']]
    if args.reuse_static_tag:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',args.reuse_static_tag):raise ValueError('Invalid static tag')
        prior=BASE/'raw'/('batch-'+args.reuse_static_tag)
        old_geometry=json.loads((prior/'geometry.json').read_text())
        if old_geometry!=json.loads((ROOT/manifest['geometry_file']).read_text()):raise ValueError('Static geometry changed')
        s0=BASE/'raw'/('sensor-'+args.reuse_static_tag+'-'+args.reuse_static_condition+'-01')
        header=json.loads((s0/'header.json').read_text())
        records=list(csv.DictReader((s0/'samples.csv').open()))
        if header['missed'] or len(records)<1500 or any(int(r['flags'])!=1 for r in records):
            raise ValueError('Prior S0 invalid/incomplete')
        for key in ('count_J4','count_J5','count_J6'):
            if len(set(r[key] for r in records))!=1:raise ValueError('Prior S0 not stationary')
    completed={'S0'} if args.reuse_static_tag else set()
    reused_qualification=[]
    for prior_tag in args.reuse_qualification_tag or []:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',prior_tag):raise ValueError('Invalid qualification tag')
        prior=BASE/'raw'/('batch-'+prior_tag)
        if json.loads((prior/'geometry.json').read_text())!=json.loads((ROOT/manifest['geometry_file']).read_text()):
            raise ValueError('Qualification geometry changed')
        old=json.loads((prior/'manifest.json').read_text())
        old_rows={r['id']:dict(old['common'],**r) for r in old['conditions']}
        for item in manifest['conditions']:
            key=item['id']
            if key not in ('Q1','Q2','Q3','B'):continue
            if key not in old_rows:continue
            row=dict(manifest['common'],**item)
            if row!=old_rows[key]:raise ValueError('Qualification settings changed')
            passed=[]
            for rep in range(1,row['repeats']+1):
                m=BASE/'raw'/f'motor-{prior_tag}-{key}-{rep:02}'
                s=BASE/'raw'/f'sensor-{prior_tag}-{key}-{rep:02}'
                if not (m/'quality.json').exists():break
                events=[json.loads(x) for x in (m/'motor.jsonl').read_text().splitlines()]
                q=json.loads((m/'quality.json').read_text());g=manifest['quality_gate']
                h=json.loads((s/'header.json').read_text())
                records=list(csv.DictReader((s/'samples.csv').open()))
                if (not any(e.get('result')=='sequence_complete' for e in events) or h['missed']
                    or not records or any(int(r['flags'])!=1 for r in records)
                    or q['max_abs_error_deg']>g['commissioning_max_abs_error_deg']
                    or q['rms_error_deg']>g['commissioning_rms_error_deg']):break
                passed.append(str(m))
            if len(passed)==row['repeats']:
                completed.add(key);reused_qualification.extend(passed)
    conditions=expanded_conditions(manifest,selected,completed)
    for r in conditions:
        print(r['id'],r['purpose'],f"sets={r['repeats']}",
              f"seconds={r.get('reference_duration_s',r.get('static_seconds')):.2f}",flush=True)
    if args.plan_output:
        with args.plan_output.open('x') as f:
            json.dump({'hardware_executed':False,'conditions':conditions},f,indent=2)
    if not args.execute:return
    if not args.serial:raise ValueError('Hardware execution requires --serial or ODOM_STLINK_SERIAL')
    if not args.tag or not re.fullmatch(r'[A-Za-z0-9_-]+',args.tag):
        raise ValueError('Execution requires a unique simple --tag')
    batch=BASE/'raw'/('batch-'+args.tag)
    batch.mkdir(exist_ok=False)
    (batch/'manifest.json').write_text(json.dumps(manifest,indent=2))
    (batch/'geometry.json').write_text((ROOT/manifest['geometry_file']).read_text())
    snapshot=batch/'source-snapshot';snapshot.mkdir()
    sources=[]
    for name in ('robstride_cascade.py','robstride_swing.py','swing_profiles.py','run_swing_matrix.py','verify_motor_stop.py'):
        source=ROOT/'tools/experiments'/name;data=source.read_bytes()
        (snapshot/name).write_bytes(data)
        sources.append({'path':str(source.relative_to(ROOT)),'sha256':hashlib.sha256(data).hexdigest()})
    (snapshot/'sources.json').write_text(json.dumps(sources,indent=2))
    if args.reuse_static_tag:
        (batch/'reused-static.json').write_text(json.dumps({'source_tag':args.reuse_static_tag,'source_condition':args.reuse_static_condition,'sensor_directory':str(s0)},indent=2))
    if reused_qualification:
        (batch/'reused-qualification.json').write_text(json.dumps(reused_qualification,indent=2))
    serial=args.serial
    counter=0
    def call(command,check=True):
        nonlocal counter
        counter+=1
        with (batch/f'command-{counter:03}.log').open('x') as log:
            log.write(json.dumps(command)+'\n');log.flush()
            result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        if check and result.returncode:raise RuntimeError(f'Command failed; see {batch}/command-{counter:03}.log')
        return result.returncode
    def capture(*items):
        shell=shutil.which('pwsh')
        if not shell:raise RuntimeError('PowerShell 7/pwsh required for UTF-8 toolchain script')
        call([shell,'-NoProfile','-ExecutionPolicy','Bypass','-File',
              'firmware/scripts/swing-capture.ps1',*map(str,items),'--serial',serial])
    def home(label):
        directory=BASE/'raw'/('motor-home-'+label)
        call([sys.executable,'tools/experiments/robstride_swing.py','run','--port','COM13','--motor-id','1','--model','rs-02',
              '--ratio','1','--direction','1','--current-limit','2','--travel-deg','28',
              '--vmax','.05','--amax','.1','--motor-speed-limit','.1','--capture-hz','25',
              '--origin-json',str(BASE/'config/fixture-zero-02.json'),'--return-only',
              '--return-speed','.02','--execute','--output',str(directory)])
        call([sys.executable,'tools/experiments/verify_motor_stop.py',str(directory)])
    can_home=False
    try:
        if manifest.get('required_sensor_build'):
            capture('info','--event-json',batch/'sensor-preflight.json')
            sensor=json.loads((batch/'sensor-preflight.json').read_text())
            if sensor['build_tag']!=int(manifest['required_sensor_build'],16):
                raise RuntimeError('Sensor firmware does not match required build; no motor motion')
        for row in conditions:
            for rep in range(1,row['repeats']+1):
                label=f"{args.tag}-{row['id']}-{rep:02}"
                print('START',label,flush=True)
                if (BASE/'raw/STOP_REQUESTED').exists():raise RuntimeError('External stop latched')
                mdir=BASE/'raw'/('motor-'+label);sdir=BASE/'raw'/('sensor-'+label)
                static='static_seconds' in row
                home(label)
                can_home=True
                if static:
                    mdir.mkdir(exist_ok=False)
                    call([sys.executable,'tools/experiments/verify_motor_stop.py',str(mdir),'initial'])
                capture('start','--hz',25 if static else row['capture_hz'],
                        '--seconds',row['static_seconds'] if static else row['capture_seconds'],
                        '--event-json',BASE/'config'/('start-'+label+'.json'))
                motor_result=0
                try:
                    if static:time.sleep(row['static_seconds'])
                    else:
                        can_home=False
                        cmd=[sys.executable,'tools/experiments/robstride_cascade.py',
                             '--origin-json',str(BASE/'config/fixture-zero-02.json'),
                             '--output',str(mdir),'--execute','--extended-envelope']
                        if row.get('speed_stage'):
                            cmd.extend(['--speed-stage',str(row['speed_stage'])])
                        if manifest.get('evaluation_reference')=='measured_motor_angle':
                            cmd.append('--actual-motion-reference')
                        for key in ('profile','current_limit','kp','velocity_kp','control_amax',
                                    'speed_limit','travel_deg','capture_hz','capture_seconds',
                                    'amplitude_deg','vmax','amax'):
                            cmd.extend(['--'+key.replace('_','-'),str(row[key])])
                        motor_result=call(cmd,check=False)
                finally:
                    # Fetch preserved RAM even if the motor trial aborted.
                    try:capture('stop')
                    finally:capture('fetch','--output',sdir)
                # STOP may reject the cascade before its output directory exists.
                # Still confirm physical OFF rather than fail the verification path.
                if not mdir.exists():mdir.mkdir(exist_ok=False)
                call([sys.executable,'tools/experiments/verify_motor_stop.py',str(mdir)])
                if motor_result:raise RuntimeError('Motor aborted; remaining conditions stopped')
                can_home=True
                header=json.loads((sdir/'header.json').read_text())
                if manifest.get('required_sensor_build') and header['build_tag']!=int(manifest['required_sensor_build'],16):
                    raise RuntimeError('Sensor firmware changed during batch')
                records=list(csv.DictReader((sdir/'samples.csv').open()))
                if header['missed'] or not records or any(int(r['flags'])!=1 for r in records):
                    raise RuntimeError('Sensor loss/invalid data; remaining conditions stopped')
                if not static:
                    output=BASE/'processed'/('ripple-'+label+'.json')
                    call([sys.executable,str(BASE/'analysis/robstride_ripple.py'),str(mdir),
                          '--sensor',str(sdir),'--output',str(output)])
                    derived=json.loads(output.read_text())
                    metrics=derived['motor'];gate=manifest['quality_gate']
                    quality={k:metrics[k] for k in ('max_abs_error_deg','rms_error_deg','ripple_rms_radps')}
                    quality['reference_vmax']=row['vmax']
                    quality['gyro_ripple_rms_radps']=derived['sensor']['ripple_rms_radps']
                    quality['acceptance_targets_met']=(metrics['max_abs_error_deg']<=gate['max_abs_error_deg']
                        and metrics['rms_error_deg']<=gate['rms_error_deg']
                        and metrics['ripple_rms_radps']<=gate['max_relative_motor_ripple']*row['vmax']
                        and quality['gyro_ripple_rms_radps']<=gate['max_relative_gyro_ripple']*row['vmax'])
                    quality['evaluation_reference']=manifest.get('evaluation_reference','command_tracking')
                    quality['tracking_only_diagnostic']=manifest.get('evaluation_reference')=='measured_motor_angle'
                    (mdir/'quality.json').write_text(json.dumps(quality,indent=2))
                    # Stop poor commissioning while preserving non-ideal but
                    # bounded trials for comparison; acceptance stays separate.
                    if (manifest.get('evaluation_reference')!='measured_motor_angle' and
                        (metrics['max_abs_error_deg']>gate['commissioning_max_abs_error_deg']
                        or metrics['rms_error_deg']>gate['commissioning_rms_error_deg'])):
                        raise RuntimeError('Tracking commissioning gate failed; batch stopped')
                print('COMPLETE',label,flush=True)
    finally:
        # Normal completion and quality failure: return automatically. A user
        # stop/fault latch must prevent an unsolicited restart for homing.
        if can_home and not (BASE/'raw/STOP_REQUESTED').exists() and not (BASE/'raw/GAIN_RESTORE_REQUIRED.json').exists():
            home(args.tag+'final')


if __name__=='__main__':main()
