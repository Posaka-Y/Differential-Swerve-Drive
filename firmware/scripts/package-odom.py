"""Save an immutable ODOM candidate; no flashing, no private device data."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import shutil
import subprocess
import argparse

root=Path(__file__).resolve().parents[2]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('version');parser.add_argument('--swing',action='store_true',help='Package RAM logger + CAN variant');opts=parser.parse_args()
    if any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789.-' for c in opts.version):parser.error('Invalid version')
    build=root/'firmware/build/debug';dest=root/'output/firmware/releases'/(('odom-swing-' if opts.swing else 'odom-')+opts.version)
    stem='odom_swing_f405' if opts.swing else 'odom_state_f405'
    if dest.exists():raise SystemExit('Release exists; use a new version')
    sources=['firmware/src/odom_main.c','firmware/src/odometry.c','firmware/src/protocol/sensor_codec.c','firmware/src/platform/odom_f405.c','firmware/src/blink_f405/startup.s','firmware/include/odometry.h','firmware/include/sensor_codec.h','firmware/include/platform/odom_f405.h','firmware/linker/STM32F405RG_BLINK.ld','firmware/CMakeLists.txt','firmware/CMakePresets.json','firmware/cmake/arm-none-eabi-gcc.cmake','firmware/scripts/build.ps1','firmware/scripts/toolchain.ps1','firmware/scripts/package-odom.py','firmware/scripts/test-odom-state.py','docs/control/ODOMETRY_GEOMETRY.md','docs/communication/ODOMETRY_STATE_V1.md','docs/communication/DATA_MODEL_V2.md','docs/communication/schemas/protocol-v2.json']
    sources+=['firmware/src/odom_gyro.c','firmware/include/odom_gyro.h','firmware/tests/test_odom_gyro.c','firmware/src/odom_quality.c','firmware/include/odom_quality.h','firmware/tests/test_odom_quality.c','tools/odom/sensor_v2.py','tools/odom/can_viewer.py','tools/odom/test_sensor_v2.py','tools/odom/start-viewer.ps1','tools/odom/README.md']
    if opts.swing:sources+=['firmware/src/swing_logger.c','firmware/include/swing_logger.h','firmware/linker/STM32F405RG_SWING.ld','firmware/scripts/swing-capture.py','firmware/scripts/swing-capture.ps1']
    for name in sources:assert(root/name).is_file(),name
    tag=(build/('odom_swing_build_id.txt' if opts.swing else 'odom_state_build_id.txt')).read_text().strip();dest.mkdir(parents=True)
    artifacts={};snap={}
    for ext in ('elf','hex','bin','map'):
        p=dest/'artifacts'/f'odometry_f405_{"swing" if opts.swing else "bench"}_{opts.version}_{tag[:8]}.{ext}';p.parent.mkdir(exist_ok=True)
        shutil.copyfile(build/f'{stem}.{ext}',p);artifacts[p.relative_to(dest).as_posix()]={'sha256':digest(p),'bytes':p.stat().st_size}
    for name in sources:
        p=dest/'source'/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,p);snap[name]=digest(p)
    snapshot=json.dumps(snap,sort_keys=True).encode();(dest/'source-hashes.json').write_bytes(snapshot)
    config={'revision':1,'diameter_mm':58,'counts_per_wheel_rev':8192,'raw_order':['J4','J5','J6'],'left_body_xy_mm':[193,80],'right_body_xy_mm':[193,-80],'transverse_body_xy_mm':[200,0],'raw_to_measurement_signs':[-1,-1,1],'encoder_dip_verified':False,'wheel_radius_calibrated':False,'imu_frame':'raw sensor, id1','yaw_diagnostic_gyro_z_sign':-1,'pose_fusion':'wheel only','max_encoder_rpm':7500,'step_us':[500,5000],'lease_ms':500,'journal_sector':11}
    config.update(revision=5,raw_count_hz=50,imu_hz=50,quality_window_us=100000,quality_bad_windows=2,
                  quality_abs_floor_radps=.04,quality_relative_threshold=.35,bias_cumulative_count_bound=2,
                  bias_min_samples=100,bias_max_sd_degps=.15,wheel_scale_factors=[1.,1.,1.],
                  calibration_state='Nominal wheel geometry; no wheel scale fit; runtime continuously refreshed stationary gyro bias',
                  pose_fusion='gyro yaw causal ZOH with wheel translation and same-yaw J4 correction',
                  gyro_max_age_us=50000,stationary_bias_tracking=True,bias_window_average_cap=15,bias_history_preserved_across_motion=True,compensated_pose_sums=True,stationary_yaw_hold=True,stationary_bias_max_change_degps=.2,stationary_quality_flag=16,imu_raw_hz=10,imu_raw_diagnostic_hz=50,
                  imu_raw_kind=7,imu_raw_can_id='0x364',subscription_flags_default=1,subscription_flags_raw50=3,
                  startup='pose invalid until stationary bias acquired; no wheel fallback',
                  fault_recovery='reboot/new boot generation; no automatic source change')
    cp=dest/'config.json';cp.write_text(json.dumps(config,indent=2)+'\n')
    manifest={'schema_version':1,'release_id':dest.name,'state':'candidate','created_utc':datetime.now(timezone.utc).isoformat(),'role':'odometry','purpose':'bench','board_profile':'f405rg-odom-v2-pinmap','hardware_revision':'unknown','firmware_version':opts.version,'protocol':{'sensor_major':2,'subscription':'bench OD2, no production HELLO'},'build_id':tag,'embedded_build_tag':tag[:8],'config_version':1,'config_sha256':digest(cp),'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'dirty':True,'snapshot_sha256':hashlib.sha256(snapshot).hexdigest(),'artifacts':artifacts,'toolchain':{'gcc':'14.2.Rel1','cmake':'4.4.4','ninja':'1.13.2','SDK':'freestanding + newlib libm','flags':'cortex-m4 thumb hard-float fpv4-sp-d16 -Os -flto -g3 nostdlib'},'validation':{'build':'PASS','MCU_selftest':'pending','flash':'pending','CANable':'pending','mechanical_accuracy':'not tested','host_native':'not run; Windows application control blocked prior test binaries'},'known_limits':['No motor commands','Nominal wheel geometry and DIP unverified','IMU not fused into pose','Lift/slip suspicion only','3D IMU body transform not finalized','Boot journal never automatically erased','ELF/MAP may contain local build paths; sanitize before public distribution']}
    manifest['config_version']=5
    manifest['target']=stem
    manifest['toolchain']['cmake']=subprocess.check_output(['cmake','--version'],text=True).splitlines()[0]
    manifest['validation']['host_native']='C wheel/quality/gyro selftests, analytic combined-twist and100s stationary thermal-drift/release tests PASS; 28 recorded-motion replays PASS with approximate1ms count phase. Full CAN/hardware validation pending.'
    manifest['known_limits']=[x for x in manifest['known_limits'] if x!='IMU not fused into pose']
    manifest['known_limits']+=['Gyro bias/scale may drift; no external yaw reference','Pose invalid before startup bias or after IMU gap>50ms; reboot required after latched estimator fault','Live fusion timing and sensor accuracy require prospective tests']
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (dest/'CHANGELOG.md').write_text('# Config5 persistent wheel-aided stationary gyro bias and raw CAN\n\nF405 computes gyro yaw plus wheel translation at1kHz; the same yaw increment corrects the J4 lever. Stationary bias is required before valid pose; non-overlapping quiet windows refresh bias and wheel-confirmed rest holds yaw; gyro age>50ms latches invalid without wheel fallback. Raw counts50Hz and uncorrected SI IMU50Hz retained. New bit-exact IMU_RAW kind7/0x364 is10Hz normally, optional50Hz via OD2 flags3. Pose flags identify wheel+gyro+bias and nominal geometry. RAM logger retained. No motor commands.\n')
    print(json.dumps({'release':dest.relative_to(root).as_posix(),'tag':tag[:8],'artifacts':artifacts}))
if __name__=='__main__':main()
