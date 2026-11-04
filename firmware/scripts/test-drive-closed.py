"""Previously validated closed-loop drive controller on the FD carrier. Defaults to monitor.

Requires the exact expected build tag, current boot, calibrated AMT, both fresh
stationary motor feedback and 1 second of valid baseline before any START.
"""
import argparse
import json
import struct
import time
from pathlib import Path
import can

def before_node_deadline(snapshot_us,first_active_us,duration_ms):
    # Node clocks are independent of PC wall time; allow one observation edge.
    return ((snapshot_us-first_active_us)&0xffffffff)<duration_ms*1000-10000

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--profile',type=int,choices=range(12),default=11)
    ap.add_argument('--unit', type=int, default=1, choices=(1, 2, 3))
    ap.add_argument('--mode', choices=('monitor', 'wheel', 'steer', 'mixed'), default='monitor')
    ap.add_argument('--wheel-rpm', type=float, default=30)
    ap.add_argument('--angle-deg', type=float, default=45)
    ap.add_argument('--duration-ms', type=int, default=4000)
    ap.add_argument('--drop-heartbeat', action='store_true')
    ap.add_argument('--stop-after-ms', type=int)
    ap.add_argument('--output', required=True)
    ap.add_argument('--program',help='JSON list of at_s/wheel_rpm/steer_offset_deg goals in one run')
    ap.add_argument('--dataset-output');ap.add_argument('--dataset-release');ap.add_argument('--require-ident',action='store_true')
    a = ap.parse_args()
    program=json.loads(Path(a.program).read_text(encoding='utf-8-sig')) if a.program else None
    if program:
        if program[0]['at_s']!=0 or any(not -600<=r['wheel_rpm']<=600 or not -90<=r['steer_offset_deg']<=90 or not 0<=r['at_s']<a.duration_ms/1000-4 for r in program) or any(program[i]['at_s']<=program[i-1]['at_s'] for i in range(1,len(program))):
            ap.error('Invalid continuous program')
        a.mode='mixed';a.wheel_rpm=program[0]['wheel_rpm'];a.angle_deg=program[0]['steer_offset_deg']
    if not -600 <= a.wheel_rpm <= 600 or not -90 <= a.angle_deg <= 90 or not 1500 <= a.duration_ms <= 90000:
        ap.error('wheel +/-600rpm, angle +/-90deg, duration1500..90000ms')
    path = Path(a.output)
    if path.exists():
        ap.error('Log exists; choose a new output')
    path.parent.mkdir(parents=True, exist_ok=True)
    timing = can.BitTimingFd.from_sample_point(f_clock=80000000, nom_bitrate=1000000,
        nom_sample_point=80, data_bitrate=2000000, data_sample_point=75)
    bus = can.Bus(interface='slcan', channel=a.port, timing=timing,
                  sleep_after_open=.1, timeout=.01)
    uid = a.unit
    states, diagnostics, results = [], [], []
    ident_count=ident_gaps=0
    ident_last=None
    boot = info = last_seq = None
    sequence_gaps = 0
    error_frames = 0
    sent_at = None
    pulse = None
    configured=False
    config_at=0
    last_heartbeat=0
    program_index=1
    pending_update=None
    update_at=0
    program_events=[]
    saw_active=False
    node_run_start_us=None
    repeated = stopped = False
    # Different invocations advance within one OS uptime; refuse exhaustion.
    hostseq = int(time.monotonic() * 1000)
    if not 0 < hostseq < 0xffffff00:
        raise RuntimeError('Host sequence exhausted; new node boot required')

    def send(ident, payload):
        bus.send(can.Message(arbitration_id=ident, is_extended_id=False,
                            is_fd=True, bitrate_switch=True, data=payload))

    try:
        bus.close(); bus._write('A0'); bus._write('M0'); bus.open()
        until = time.monotonic() + .65
        while time.monotonic() < until:
            bus.recv(.01)
        start = time.monotonic()
        next_heartbeat = start
        with path.open('w', encoding='utf-8') as log:
            while time.monotonic() - (sent_at if sent_at is not None else start) < a.duration_ms/1000 + 2:
                now = time.monotonic()
                if now >= next_heartbeat and not (a.drop_heartbeat and sent_at is not None):
                    hostseq += 1
                    send(0x6a0+uid, b'JG1\x01'+struct.pack('<I', hostseq))
                    last_heartbeat=now
                    next_heartbeat = now + .02
                if sent_at is not None:
                    if program and program_index<len(program) and now-sent_at>=program[program_index]['at_s'] and now-last_heartbeat>=.008 and now-update_at>.2:
                        goal=program[program_index]
                        if pending_update is None:
                            pending_update=(hostseq,struct.pack('<QIIiiQ',boot,struct.unpack_from('<I',pulse,8)[0],hostseq,
                                round(goal['wheel_rpm']*1000),round(goal['steer_offset_deg']*1000),0))
                        send(0x620+uid,pending_update[1]);update_at=now
                    if a.stop_after_ms is not None and not stopped and (now-sent_at)*1000 >= a.stop_after_ms:
                        send(0x680+uid, b''); stopped = True
                    if now-sent_at > .65 and not repeated and not a.drop_heartbeat:
                        send(0x660+uid, pulse)  # replay must never restart
                        repeated = True
                    if a.drop_heartbeat and now-sent_at > .8:
                        # Resume telemetry only, never another START.
                        a.drop_heartbeat = False
                m = bus.recv(.005)
                if m is None:
                    continue
                if m.is_error_frame:
                    error_frames += 1
                    raise AssertionError('CAN error frame')
                ident = m.arbitration_id
                if ident not in (0x2b0+uid, 0x2d0+uid, 0x2f0+uid, 0x690+uid, 0x6d0+uid, 0x6e0+uid,0x640+uid,0x630+uid):
                    continue
                assert m.is_fd and m.bitrate_switch and not m.is_extended_id
                d = bytes(m.data)
                entry = {'t': now-start, 'id': hex(ident), 'hex': d.hex()}
                if ident == 0x2f0+uid:
                    assert len(d)==64
                    nb,iseq,_=struct.unpack_from('<QII',d)
                    if boot is not None:assert nb==boot,'IDENT boot changed'
                    if ident_last is not None:
                        assert iseq>ident_last,'IDENT sequence regressed'
                        ident_gaps+=iseq-ident_last-1
                    ident_last=iseq;ident_count+=1
                elif ident == 0x630+uid:
                    assert len(d)==20 and struct.unpack_from('<Q',d)[0]==boot
                    assert pulse is not None and struct.unpack_from('<I',d,8)[0]==struct.unpack_from('<I',pulse,8)[0]
                    if pending_update and struct.unpack_from('<I',d,12)[0]==pending_update[0]:
                        if d[16]==1:
                            event=dict(goal=program[program_index],host_t=now-sent_at,node_us=states[-1]['us'],request_sequence=pending_update[0])
                            program_events.append(event);entry['program_update_accepted']=event;program_index+=1
                        pending_update=None
                elif ident == 0x640+uid:
                    assert len(d)==16 and struct.unpack_from('<Q',d)[0]==boot
                    configured=d[8]==a.profile and d[9]==1
                    entry['config_accepted']=configured
                elif ident == 0x2b0+uid:
                    assert len(d) == 64
                    cb, epoch, nb, seq, applied, us, angle, rate, wheel, m1, m2, flags, validity, errors = struct.unpack('<QQQIIIiiiiiHHI', d)
                    assert cb == epoch == applied == 0
                    if boot is not None:
                        assert nb == boot, 'Unexpected node reboot'
                    if last_seq is not None:
                        assert seq > last_seq, 'Regressed state sequence'
                        sequence_gaps += seq-last_seq-1
                    last_seq = seq
                    state = dict(t=now-start, boot=nb, seq=seq, us=us, angle=angle,
                                 rpm=[m1/1000, m2/1000], wheel_rpm=wheel/1000, steer_rate_deg_s=rate/1000, flags=flags, validity=validity, errors=errors)
                    states.append(state)
                    if sent_at is None:
                        assert not flags & 1, 'Unexpected output before START'
                    assert errors == 0 and validity & 25 == 25, 'Invalid sensors'
                    if flags&1:
                        saw_active=True
                        if node_run_start_us is None:node_run_start_us=us
                    if program and saw_active and not flags&1 and before_node_deadline(us,node_run_start_us,a.duration_ms):
                        raise AssertionError('Continuous run stopped before deadline')
                    assert max(abs(m1), abs(m2)) < 6500000, 'Excess rotor speed'
                elif ident == 0x2d0+uid:
                    assert len(d) == 64
                    diagnostics.append(dict(t=now-start, issued=struct.unpack_from('<hh', d, 32),
                                            measured=struct.unpack_from('<hh', d, 36)))
                elif ident == 0x690+uid:
                    assert len(d) == 16
                    nb, seq, reason, used, mode, active = struct.unpack('<QIBBBB', d)
                    if boot is not None:
                        assert nb == boot
                    results.append(dict(t=now-start, sequence=seq, reason=reason,
                                        used=used, mode=mode, active=active))
                elif ident == 0x6d0+uid:
                    assert len(d) == 8
                    tag, raw, unit, flags = struct.unpack('<IHBB', d)
                    assert unit == uid and f'{tag:08x}' == a.tag.lower(), 'Wrong build/unit'
                    assert flags & 2, 'No stored calibration'
                    info = dict(tag=f'{tag:08x}', raw=raw, unit=unit)
                else:
                    assert len(d) == 8
                    nb = struct.unpack('<Q', d)[0]
                    assert boot is None or nb == boot, 'Unexpected boot change'
                    boot = nb
                log.write(json.dumps(entry)+'\n')
                if a.mode != 'monitor' and sent_at is None and now-start >= 1:
                    assert boot and info and len(states) >= 150 and results, 'Baseline incomplete'
                    assert not results[-1]['used'], 'One-shot already consumed; explicit reset required'
                    assert max(abs(x) for s in states for x in s['rpm']) <= 19, 'Not stationary'
                    assert max(s['angle'] for s in states)-min(s['angle'] for s in states) <= 264, 'Angle moving'
                    if not configured:
                        if now-config_at>.2 and now-last_heartbeat>=.008:
                            send(0x650+uid,struct.pack('<QIB3x',boot,hostseq,a.profile))
                            config_at=now
                        continue
                    if now-last_heartbeat<.008:
                        continue
                    pulse = struct.pack('<QIiiIQ', boot, hostseq,
                                        round(a.wheel_rpm*1000) if a.mode in ('wheel','mixed') else 0,
                                        round(a.angle_deg*1000) if a.mode in ('steer','mixed') else 0, a.duration_ms, 0)
                    send(0x660+uid, pulse)
                    sent_at = now
    finally:
        # Stop has priority even after assertion/USB failures. Node timeout is independent.
        if a.mode != 'monitor':
            try:
                send(0x680+uid, b'')
                time.sleep(.05)
            except Exception:
                pass
        bus.shutdown()
    assert states and info and boot and results and not error_frames
    summary = dict(profile=a.profile,mode=a.mode, wheel_request=a.wheel_rpm if a.mode in ('wheel','mixed') else 0, angle_request=a.angle_deg if a.mode in ('steer','mixed') else 0, duration_ms=a.duration_ms,program=program,program_updates=program_events,
        boot=boot, info=info, states=len(states), diagnostics=len(diagnostics),
        sequence_gaps=sequence_gaps, error_frames=error_frames,ident_frames=ident_count,ident_sequence_gaps=ident_gaps,
        angle_start=states[0]['angle'], angle_end=states[-1]['angle'],
        angle_min=min(s['angle'] for s in states), angle_max=max(s['angle'] for s in states),
        wheel_min=min(s['wheel_rpm'] for s in states), wheel_max=max(s['wheel_rpm'] for s in states),
        rpm_min=[min(s['rpm'][i] for s in states) for i in range(2)],
        rpm_max=[max(s['rpm'][i] for s in states) for i in range(2)],
        last_state=states[-1], last_result=results[-1], results=results,
        max_issued=max(abs(v) for d in diagnostics for v in d['issued']))
    Path(str(path)+'.summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k != 'results'}, indent=2))
    assert not states[-1]['flags'] & 1 and not results[-1]['active']
    assert max(abs(v) for v in states[-1]['rpm']) <= 19, 'Final rotor not stopped'
    if a.mode != 'monitor':
        assert sent_at is not None and results[-1]['used'] and results[-1]['sequence'], 'START not accepted'
        assert any(r['active'] for r in results), 'Pulse not observed'
        assert results[-1]['reason'] in (2, 3, 5, 6, 7), 'Unexpected stop reason'
    if program:
        assert program_index==len(program),'Not all program goals were accepted'
        assert results[-1]['reason']==2,'Program did not end at its node deadline'
    if a.require_ident:assert ident_count>a.duration_ms/1000*180 and ident_gaps==0,'IDENT capture incomplete'
    if ident_count and a.dataset_output is None:a.dataset_output=str(path)+'.dataset'
    if a.dataset_output:
        if a.dataset_release is None:
            root=Path(__file__).resolve().parents[2]
            matches=[]
            for manifest in (root/'output/firmware/releases').glob('drive-closed-*/manifest.json'):
                if json.loads(manifest.read_text()).get('embedded_build_tag')==a.tag.lower():matches.append(manifest.parent)
            if len(matches)==1:a.dataset_release=str(matches[0])
        from drive_dataset import export_episode
        data=export_episode(path,a.dataset_output,a.dataset_release)
        print(json.dumps({'dataset':a.dataset_output,'source_mode':data['source_mode'],'rows':data['rows'],'quality':data['quality']}))


if __name__ == '__main__':
    main()
