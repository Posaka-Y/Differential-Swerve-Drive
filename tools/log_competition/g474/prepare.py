"""Apply only to an isolated verified DEV7 build tree. Never issue a motion command."""
import argparse
import shutil
from pathlib import Path
from tools.log_competition.run import extract, SIZES

parser = argparse.ArgumentParser()
parser.add_argument('tree',type=Path)
parser.add_argument('mcap',type=Path)
args = parser.parse_args()
root = args.tree/'firmware/canonical'
assert (args.tree/'firmware/build/canonical-relay/central_v3_g474.bin').exists()
import hashlib
assert hashlib.sha256((args.tree/'firmware/build/canonical-relay/central_v3_g474.bin').read_bytes()).hexdigest()=='db1caed5d73f5952e63fbdd446b2b0ae2d8afd23c9686465bf0dc398a3ae169e'
ids, data = extract(args.mcap,True)
streams = [[] for _ in SIZES]
pos = 0
for i in ids:
    streams[i].append(data[pos+1:pos+1+SIZES[i]])
    pos += SIZES[i]+1
# Start at first nonzero wheel target in a compact central record.
first = next(j for j,x in enumerate(streams[1]) if any(x[k:k+4]!=bytes(4) for k in (44,76,108)))
events = []
for ms in range(2000):
    if ms%5==0:
        events.append((ms,int(ms%20!=0)))
    for i,phase in enumerate((1,7,13,1,3,5,11)):
        if ms%20==phase:
            events.append((ms,i+2))
    if ms%5 in (1,2,3):
        events.append((ms,8+ms%5))
out=bytearray()
idx=[first//3,first]+[first//3]*7+[0]*3
for (ms,i),(after,_) in zip(events,events[1:]+[(2000,0)]):
    out.append(i)
    out.extend(streams[i][idx[i]%len(streams[i])])
    idx[i]+=1
    out.append(after-ms)
(root/'fixture.inc').write_text('static const uint8_t fixture[]={'+','.join(map(str,out))+'};\n')
(args.tree/'fixture.bin').write_bytes(out)
for name in ['codec.h','replay.h']:
    shutil.copy(Path(__file__).with_name(name),root/name)

def edit(file,old,new):
    p=root/file
    s=p.read_text()
    assert s.count(old)==1,old
    p.write_text(s.replace(old,new))

app='central_v3_app.cpp'
main='central_v3_main.cpp'
edit(main,'static void coil(bool on) { GPIOC->BSRR=on && estop_ok() ? 2 : 2u<<16; }',
     'static void coil(bool) { GPIOC->BSRR=2u<<16; }')
edit('central_v3_app.h','    void trace_poll(uint64_t us);','''    void trace_poll(uint64_t us);
    void replay_poll(uint64_t us,uint64_t deadline,bool room);''')
edit(app,'#include "central_v3_app.h"','''#include "central_v3_app.h"
#include "replay.h"
static logbench::Replay replay;''')
edit(app,'void CentralApp::read_host(uint64_t us)','''void CentralApp::replay_poll(uint64_t us,uint64_t deadline,bool room){
    replay.poll(us,deadline,room,io.maintenance_ok() && !op.motor_power_enable && !op.output_permitted,
                io,seq,usb_drops,drive_link.rx_loss_events+can1_rx_loss_events);
}
void CentralApp::read_host(uint64_t us)''')
edit(app,'        if (!decoder.push(bytes[i],p) || p.header.flags) continue;', '''        if (!decoder.push(bytes[i],p) || p.header.flags) continue;
        if(p.header.type==0x39 && connected && !replay.start && io.maintenance_ok() &&
           op.state==OperationState::Off && !op.output_permitted && !op.motor_power_enable){
            struct Request {uint64_t boot; uint32_t mode, seconds;} q{};
            if(p.read(q) && q.boot==boot && q.mode<=2 && q.seconds && q.seconds<=60){
                trace_queue.clear(); replay={}; replay.ring=&trace_queue;
                replay.start=us;replay.seconds=q.seconds;replay.mode=q.mode;
            }
        }
        if(p.header.type!=HELLO && p.header.type!=TIME_SYNC)continue;
        if(p.header.type==HELLO)replay.start=0;''')
edit(app,'void CentralApp::trace_work(uint32_t duration)\n{','''void CentralApp::trace_work(uint32_t duration)
{
    replay.tick(last_tick);''')
edit(main,'        if (app.tracing() &&','''        app.replay_poll(us+uint32_t(clock_micros()-now),next,usb_trace_room());
        if (app.tracing() &&''')
