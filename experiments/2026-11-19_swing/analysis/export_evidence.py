"""Publish selected reproducible experiment logs; originals stay untouched.
Binary sensor records/CSV remain byte-identical. JSON metadata removes local
probe identities and normalizes workspace paths. Excludes Flash, calibration
origins, failed mounting trials, caches, and command transcripts.
"""
import hashlib,json,zipfile
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE.parents[1]
TAGS=('r400fixed1','r400acc1','r400fast1','r400hs05q','r400hs10q','r400hsrep1','r400actual1',
      'r90d','r90g3','r90g4','r45h1','r45c1')

def clean(value):
    if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if k not in ('stlink_serial','serial','origin_json')}
    if isinstance(value,list):return [clean(x) for x in value]
    if isinstance(value,str):
        value=value.replace('\\','/')
        marker='/Differential-Swerve-Drive/'
        if marker in value:value=value.split(marker,1)[1]
        return value
    return value

def main():
    out=BASE/'published';out.mkdir(exist_ok=True)
    archive=out/'selected-logs.zip'
    if archive.exists():raise FileExistsError(archive)
    selected=set()
    for tag in TAGS:
        batch=BASE/'raw'/('batch-'+tag)
        for name in ('manifest.json','geometry.json','reused-static.json','evaluation-status.json'):
            if (batch/name).exists():selected.add(batch/name)
        for folder in (BASE/'raw').glob('sensor-'+tag+'-*'):
            label=folder.name.removeprefix('sensor-')
            for name in ('records.bin','samples.csv','header.json'):
                if (folder/name).exists():selected.add(folder/name)
            motor=BASE/'raw'/('motor-'+label)
            for name in ('motor.jsonl','settings.json','quality.json','trajectory.json','stop-readback.json'):
                if (motor/name).exists():selected.add(motor/name)
            start=BASE/'config'/('start-'+label+'.json')
            if start.exists():selected.add(start)
    files=[]
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in sorted(selected):
            original=p.read_bytes();data=original
            if p.suffix=='.json':data=(json.dumps(clean(json.loads(original)),ensure_ascii=False,indent=2)+'\n').encode()
            elif p.suffix=='.jsonl':data=('\n'.join(json.dumps(clean(json.loads(x)),ensure_ascii=False) for x in original.decode().splitlines())+'\n').encode()
            name=p.relative_to(BASE).as_posix();z.writestr(name,data)
            files.append(dict(path=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),original_sha256=hashlib.sha256(original).hexdigest(),metadata_sanitized=data!=original))
    manifest=dict(tags=TAGS,archive=archive.name,archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),files=files,
                  excluded='r90a/b/c mounting/connector failures and other exploratory trials kept locally; exact Flash backups and saved motor zero never exported',
                  interpretation='r90g3 deliberately includes fixed-bias drift and interrupted F1 as diagnostic, not acceptance; geometry remains nominal/conditional')
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'files':len(files),'zip_bytes':archive.stat().st_size,'sha256':manifest['archive_sha256']}))

if __name__=='__main__':main()
