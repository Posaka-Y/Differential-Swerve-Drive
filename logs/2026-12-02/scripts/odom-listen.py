import sys,time,json
sys.path.insert(0,'tools/linux')
from pathlib import Path
from canable_rc import reserve_subscription_counter
import central_v2_rc,inspect
port,=Path('/dev/serial/by-id').glob('*Central_V2*')
cls=[c for n,c in vars(central_v2_rc).items() if inspect.isclass(c) and hasattr(c,'recv') and hasattr(c,'cycle')][0]
D=float(sys.argv[1]);last=None;gaps=[];n=0;gens=set();seqj={};end=time.monotonic()+D;resub=[];poses=[]
out=open(sys.argv[2],'w')
while time.monotonic()<end:
    seq,_=reserve_subscription_counter()
    try:b=cls(str(port),seq)
    except ValueError:time.sleep(1);continue
    last=None
    def rec(r):
        global last,n
        out.write(json.dumps(r)+'\n')
        if r['id']!='0x304':return
        n+=1;gens.add(r['boot']);t=r['received_monotonic_s'];poses.append(r['value'])
        if last:
            dt=t-last[0];j=r['sequence']-last[1];seqj[j]=seqj.get(j,0)+1
            if dt>.03:gaps.append((round(dt,3),j,round((r['capture_us']-last[2])/1e6,3)))
        last=(t,r['sequence'],r['capture_us'])
    b.on_record=rec
    seg=time.monotonic()+9
    try:
        while time.monotonic()<min(seg,end):
            b.recv(.01);assert not b.status or b.status['motor_en']==0
    finally:
        s=b.decoder.summary();st=b.status;b.shutdown()
    time.sleep(1)
    resub.append((dict(s['errors']),dict(s['sequence_gaps']),st['dropped'],st['overrun_events'],st.get('frames'),st.get('usb_frames')))
print('pose',n,'boots',gens,'seq steps',seqj);print('gaps>30ms',gaps[:12],len(gaps));print('segments',len(resub),'non-clean',[x for x in resub if x[0] or any(x[1].values())][:6]);print('last status',resub[-1]);print('pose',poses[0],poses[-1])
