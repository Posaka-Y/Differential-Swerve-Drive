"""CAN FD v2 commissioning monitor; optionally save jig zero once per boot.

Only JG1 subscription / boot-bound jig ARM+COMMIT are sent. No motor commands.
"""
import argparse,json,struct,time
from pathlib import Path
import can

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--port',required=True);ap.add_argument('--unit',type=int,required=True);ap.add_argument('--seconds',type=float,default=3);ap.add_argument('--output',required=True);ap.add_argument('--save-zero',action='store_true');a=ap.parse_args()
    if a.unit not in (1,2,3) or not 1<=a.seconds<=30:ap.error('Invalid unit/duration')
    timing=can.BitTimingFd.from_sample_point(f_clock=80000000,nom_bitrate=1000000,nom_sample_point=80,data_bitrate=2000000,data_sample_point=75)
    bus=can.Bus(interface='slcan',channel=a.port,timing=timing,sleep_after_open=.1,timeout=.01)
    states=[];diag=[];info=None;boot=None;save_result=None;decode_errors=0;sequence_gaps=0;last_seq=None;hostseq=int(time.monotonic()*1000);armed=False;committed=False;commit_packet=None;duplicate_tested=False;saved_cal_sequence=None;raw_values=[]
    if not 0<hostseq<0xfffffc00:raise RuntimeError('Subscription counter exhausted; explicit node boot required')
    path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
    def send(ident,data):bus.send(can.Message(arbitration_id=ident,is_extended_id=False,is_fd=True,bitrate_switch=True,data=data))
    try:
        bus.close();bus._write('A0');bus._write('M0');bus.open()
        # No requests until old lease and USB backlog have expired.
        until=time.monotonic()+.65
        while time.monotonic()<until:bus.recv(.01)
        start=time.monotonic();next_request=start
        with path.open('w',encoding='utf-8') as log:
            while time.monotonic()-start<a.seconds:
                now=time.monotonic()
                if now>=next_request:hostseq+=1;send(0x6a0+a.unit,b'JG1\x01'+struct.pack('<I',hostseq));next_request=now+.1
                m=bus.recv(.01)
                if m is None:continue
                if m.arbitration_id not in (0x2b0+a.unit,0x2d0+a.unit,0x6d0+a.unit,0x6e0+a.unit,0x6f0+a.unit):continue
                if not m.is_fd or not m.bitrate_switch or m.is_extended_id:decode_errors+=1;continue
                d=bytes(m.data)
                if m.arbitration_id==0x2b0+a.unit:
                    if len(d)!=64:decode_errors+=1;continue
                    cb,epoch,nb,seq,applied,t,angle,rate,wheel,m1,m2,flags,valid,errors=struct.unpack('<QQQIIIiiiiiHHI',d)
                    if flags&1:raise AssertionError('Unexpected OUTPUT_PERMITTED')
                    if cb or epoch or valid&32:raise AssertionError('Unexpected control-session participation')
                    if last_seq is not None:
                        assert seq>last_seq,'State sequence regressed';sequence_gaps+=seq-last_seq-1
                    last_seq=seq
                    value={'boot':nb,'sequence':seq,'time_us':t,'steer_mdeg':angle,'steer_rate_mdeg_s':rate,'wheel_rpm_milli':wheel,'motor_rpm_milli':[m1,m2],'flags':flags,'validity':valid,'errors':errors};states.append(value)
                    log.write(json.dumps({'id':hex(m.arbitration_id),'state':value})+'\n')
                elif m.arbitration_id==0x2d0+a.unit:
                    assert len(d)==64;assert struct.unpack_from('<hh',d,32)==(0,0);diag.append(d.hex())
                elif m.arbitration_id==0x6d0+a.unit:
                    assert len(d)==8;tag,raw,uid,flags=struct.unpack('<IHBB',d);assert uid==a.unit;raw_values.append(raw);info={'tag':f'{tag:08x}','raw':raw,'unit':uid,'stable':bool(flags&1),'calibrated':bool(flags&2)}
                elif m.arbitration_id==0x6e0+a.unit:
                    assert len(d)==8;newboot=struct.unpack('<Q',d)[0]
                    if boot is not None:assert boot==newboot,'Node restarted during trial'
                    boot=newboot
                else:
                    assert len(d)==8;zero,raw,flags,code,cal_sequence=struct.unpack('<HHBBH',d)
                    save_result={'zero':zero,'raw':raw,'flags':flags,'code':code,'cal_sequence':cal_sequence};log.write(json.dumps({'save_result':save_result})+'\n')
                    if a.save_zero and armed and not committed:
                        assert code==0 and flags&8,'ARM rejected'
                        commit_packet=struct.pack('<Q',boot);send(0x6c0+a.unit,commit_packet);committed=True
                    elif a.save_zero and committed and not duplicate_tested and code==0 and flags&1:
                        saved_cal_sequence=cal_sequence;send(0x6c0+a.unit,commit_packet);duplicate_tested=True
                    elif duplicate_tested and code==1:
                        assert cal_sequence==saved_cal_sequence,'Duplicate changed calibration sequence'
                if a.save_zero and not armed and boot and info and info['stable']:
                    send(0x6b0+a.unit,struct.pack('<Q',boot));armed=True
    finally:bus.shutdown()
    result={'duration_s':a.seconds,'states':len(states),'diagnostics':len(diag),'sequence_gaps':sequence_gaps,'decode_errors':decode_errors,'boot':boot,'info':info,'first_state':states[0] if states else None,'last_state':states[-1] if states else None,'raw_min':min(raw_values) if raw_values else None,'raw_max':max(raw_values) if raw_values else None,'save_requested':a.save_zero,'save_result':save_result,'duplicate_tested':duplicate_tested}
    Path(str(path)+'.summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
    assert len(states)>a.seconds*150 and diag and info and boot and not decode_errors and sequence_gaps==0,'FD monitor validation failed'
    assert states[-1]['flags']&4,'AMT is not valid'
    if a.save_zero:
        assert committed and duplicate_tested and save_result['flags']&1 and save_result['code']==1,'Save/duplicate rejection not confirmed'
        assert states[-1]['validity']&1 and abs(states[-1]['steer_mdeg'])<=176,'Jig zero not applied'
if __name__=='__main__':main()
