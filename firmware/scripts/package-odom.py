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
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('version');opts=parser.parse_args()
    if any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789.-' for c in opts.version):parser.error('Invalid version')
    build=root/'firmware/build/debug';dest=root/'output/firmware/releases'/('odom-'+opts.version)
    if dest.exists():raise SystemExit('Release exists; use a new version')
    sources=['firmware/src/odom_main.c','firmware/src/odometry.c','firmware/src/protocol/sensor_codec.c','firmware/src/platform/odom_f405.c','firmware/src/blink_f405/startup.s','firmware/include/odometry.h','firmware/include/sensor_codec.h','firmware/include/platform/odom_f405.h','firmware/linker/STM32F405RG_BLINK.ld','firmware/CMakeLists.txt','firmware/CMakePresets.json','firmware/cmake/arm-none-eabi-gcc.cmake','firmware/scripts/build.ps1','firmware/scripts/toolchain.ps1','firmware/scripts/package-odom.py','firmware/scripts/test-odom-state.py','docs/control/ODOMETRY_GEOMETRY.md','docs/communication/ODOMETRY_STATE_V1.md','docs/communication/DATA_MODEL_V2.md','docs/communication/schemas/protocol-v2.json']
    for name in sources:assert(root/name).is_file(),name
    tag=(build/'odom_state_build_id.txt').read_text().strip();dest.mkdir(parents=True)
    artifacts={};snap={}
    for ext in ('elf','hex','bin','map'):
        p=dest/'artifacts'/f'odometry_f405_bench_{opts.version}_{tag[:8]}.{ext}';p.parent.mkdir(exist_ok=True)
        shutil.copyfile(build/f'odom_state_f405.{ext}',p);artifacts[p.relative_to(dest).as_posix()]={'sha256':digest(p),'bytes':p.stat().st_size}
    for name in sources:
        p=dest/'source'/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,p);snap[name]=digest(p)
    snapshot=json.dumps(snap,sort_keys=True).encode();(dest/'source-hashes.json').write_bytes(snapshot)
    config={'revision':1,'diameter_mm':58,'counts_per_wheel_rev':8192,'raw_order':['J4','J5','J6'],'left_body_xy_mm':[193,80],'right_body_xy_mm':[193,-80],'transverse_body_xy_mm':[200,0],'raw_to_measurement_signs':[-1,-1,1],'encoder_dip_verified':False,'wheel_radius_calibrated':False,'imu_frame':'raw sensor, id1','yaw_diagnostic_gyro_z_sign':-1,'pose_fusion':'wheel only','max_encoder_rpm':7500,'step_us':[500,5000],'lease_ms':500,'journal_sector':11}
    cp=dest/'config.json';cp.write_text(json.dumps(config,indent=2)+'\n')
    manifest={'schema_version':1,'release_id':dest.name,'state':'candidate','created_utc':datetime.now(timezone.utc).isoformat(),'role':'odometry','purpose':'bench','board_profile':'f405rg-odom-v2-pinmap','hardware_revision':'unknown','firmware_version':opts.version,'protocol':{'sensor_major':2,'subscription':'bench OD2, no production HELLO'},'build_id':tag,'embedded_build_tag':tag[:8],'config_version':1,'config_sha256':digest(cp),'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'dirty':True,'snapshot_sha256':hashlib.sha256(snapshot).hexdigest(),'artifacts':artifacts,'toolchain':{'gcc':'14.2.Rel1','cmake':'4.4.4','ninja':'1.13.2','SDK':'freestanding + newlib libm','flags':'cortex-m4 thumb hard-float fpv4-sp-d16 -Og -g3 nostdlib'},'validation':{'build':'PASS','MCU_selftest':'pending','flash':'pending','CANable':'pending','mechanical_accuracy':'not tested','host_native':'not run; Windows application control blocked prior test binaries'},'known_limits':['No motor commands','Nominal wheel geometry and DIP unverified','IMU not fused into pose','Lift/slip suspicion only','3D IMU body transform not finalized','Boot journal never automatically erased','ELF/MAP may contain local build paths; sanitize before public distribution']}
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');(dest/'CHANGELOG.md').write_text('# ODOM state initial candidate\n\nWheel pose/velocity with lever-arm correction, raw IMU, quality diagnostics and v2 split packets. Target self-tests execute before live acquisition.\n')
    print(json.dumps({'release':dest.relative_to(root).as_posix(),'tag':tag[:8],'artifacts':artifacts}))
if __name__=='__main__':main()
