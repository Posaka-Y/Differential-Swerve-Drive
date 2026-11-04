"""Snapshot a new immutable commissioning release; no hardware operations."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,shutil,subprocess,re
root=Path(__file__).resolve().parents[2]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    build=root/'firmware/build/debug';dest=root/'output/firmware/releases/drive-commission-0.1.0-dev.1'
    if dest.exists():raise SystemExit('Release exists; never overwrite')
    cmake=(root/'firmware/CMakeLists.txt').read_text(encoding='utf-8-sig');names=re.search(r'add_executable\(drive_commission_g474\.elf ([^)]+)\)',cmake).group(1).split()
    sources={'firmware/'+name for name in names}
    pending=list(sources)
    while pending:
        name=pending.pop();text=(root/name).read_text(encoding='utf-8-sig')
        for inc in re.findall(r'#include\s+"([^"]+)"',text):
            dep='firmware/include/'+inc
            if dep not in sources:sources.add(dep);pending.append(dep)
    sources.update(['firmware/CMakeLists.txt','firmware/CMakePresets.json','firmware/cmake/arm-none-eabi-gcc.cmake','firmware/linker/STM32G474RE_JIG.ld','firmware/scripts/build.ps1','firmware/scripts/toolchain.ps1','firmware/scripts/package-drive-commission.py','firmware/scripts/test-drive-commission.py','docs/communication/DRIVE_COMMISSION_V1.md','docs/communication/DATA_MODEL_V2.md','docs/communication/schemas/protocol-v2.json'])
    for name in sources:assert (root/name).is_file(),name
    tag=(build/'drive_commission_build_id.txt').read_text().strip();dest.mkdir(parents=True);(dest/'artifacts').mkdir();artifacts={};snapshot={}
    for ext in ('elf','hex','bin','map'):
        p=dest/'artifacts'/f'drive_g474re_bench_0.1.0-dev.1_{tag[:8]}.{ext}';shutil.copyfile(build/f'drive_commission_g474.{ext}',p);artifacts[p.relative_to(dest).as_posix()]={'sha256':sha(p),'bytes':p.stat().st_size}
    for name in sorted(sources):
        p=dest/'source'/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,p);snapshot[name]=sha(p)
    sb=json.dumps(snapshot,sort_keys=True).encode();(dest/'source-hashes.json').write_bytes(sb)
    config={'revision':1,'role':'drive','hardware_revision':'unknown','board_profile':'g474re-carrier-jig','unit_id_source':'active-low PC6/7/8 DIP; valid1..3','expected_unit_id':1,'can_nominal':1000000,'can_data':2000000,'BRS':True,'output_allowed':False,'c620_tx_allowed':False,'steer_counts_per_rev':4096,'stable_samples':40,'stable_span_ms':195,'stable_range_counts':2,'arm_timeout_ms':500,'subscription_timeout_ms':500,'boot_journal_address':'0x0807F000','zero_store_address':'0x0807F800','zero_personal_data':'stored in node Flash; not included here'}
    cp=dest/'config.json';cp.write_text(json.dumps(config,indent=2)+'\n')
    m={'schema_version':1,'role':'drive','purpose':'bench','release_id':dest.name,'firmware_version':'0.1.0-dev.1','created_utc':datetime.now(timezone.utc).isoformat(),'state':'candidate','hardware_profile':'g474re-carrier-jig','hardware_revision':'unknown','source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'dirty':True,'snapshot_sha256':hashlib.sha256(sb).hexdigest(),'build_id':tag,'embedded_build_tag':tag[:8],'config_version':1,'config_sha256':sha(cp),'protocol':{'state':'drive-can/2 exact64byte FD payload','commissioning_rpc':'JG1 bench; not production handshake'},'artifacts':artifacts,'toolchain':{'gcc':'14.2.Rel1','cmake':'4.4.4','ninja':'1.13.2','flags':'cortex-m4 thumb fpv4-sp-d16 hard-float -Og -g3 nostdlib'},'validation':{'build':'PASS; known GNU-stack warning','selftest':'pending','write_verify':'pending','CAN_FD':'pending','zero_save':'pending','motors':'not exercised'},'limits':['No motor control/enable/trajectory application','C620 transmit blocked','Not full production handshake','Jig calibration only; not runtime calibration','No automatic journal erase','ELF/MAP may contain local paths; sanitize before public distribution']}
    (dest/'manifest.json').write_text(json.dumps(m,indent=2)+'\n');(dest/'CHANGELOG.md').write_text('# Drive commissioning initial firmware\n\nOutput-disabled, production CAN-FD state layout, jig zero storage, boot journal. Not motion-control firmware.\n')
    print(json.dumps({'release':dest.relative_to(root).as_posix(),'tag':tag[:8],'artifacts':artifacts}))
if __name__=='__main__':main()
