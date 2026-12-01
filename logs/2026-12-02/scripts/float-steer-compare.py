"""Settling time (within 1 deg, held 0.2 s) and wheel coupling per steer step."""
import csv,gzip,json,sys
from pathlib import Path
for d in sys.argv[1:]:
    run=Path(d);print(run.name)
    ev=[json.loads(l) for l in (run/'converted/events.jsonl').open()]
    for st in (e for e in ev if e.get('event')=='float_step' and e['kind']=='steer'):
        out=[]
        for u in (1,2,3):
            f=run/'converted/signals'/f'u{u}_state.csv.gz'
            rows=list(csv.DictReader(gzip.open(f,'rt')))
            if not out and st['deg']==45: print(' cols',[c for c in rows[0]][:14])
            col=next(c for c in rows[0] if 'steer' in c and 'deg' in c and 'rate' not in c)
            w=[(float(r['t_host'])-st['t'],float(r[col]),float(r['wheel_body_rpm'])) for r in rows if r[col] and r['wheel_body_rpm']]
            w=[x for x in w if 0<=x[0]<st['seconds']]
            final=sum(x[1] for x in w[-10:])/10
            bad=[x[0] for x in w if abs(x[1]-final)>1]
            out.append((f'settle {max(bad) if bad else 0:.2f}s',f'overshoot {max((x[1]-final)*(1 if final>=w[0][1] else -1) for x in w):.1f}',f'final {final:.1f}',f'couple {max(abs(x[2]) for x in w):.1f}'))
        print(st['deg'],out)
