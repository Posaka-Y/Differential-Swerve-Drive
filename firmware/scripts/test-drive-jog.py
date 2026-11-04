"""Finite drive bench pulse. Defaults to read-only monitoring (no START).

Requires the exact expected build tag, current boot, calibrated AMT, both fresh
stationary motor feedback and 1 second of valid baseline before any START.
"""
import argparse
import json
import struct
import time
from pathlib import Path
import can


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--unit', type=int, default=1, choices=(1, 2, 3))
    ap.add_argument('--mode', choices=('monitor', 'wheel', 'steer'), default='monitor')
    ap.add_argument('--current', type=int, default=300)
    ap.add_argument('--duration-ms', type=int, default=200)
    ap.add_argument('--drop-heartbeat', action='store_true')
    ap.add_argument('--stop-after-ms', type=int)
    ap.add_argument('--output', required=True)
    a = ap.parse_args()
    if not 0 < abs(a.current) <= 1000 or not 10 <= a.duration_ms <= 300 or a.duration_ms % 10:
        ap.error('current must be +/-1..1000; duration 10..300ms in 10ms steps')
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
    boot = info = last_seq = None
    sequence_gaps = 0
    error_frames = 0
    sent_at = None
    pulse = None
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
            while time.monotonic() - start < 4:
                now = time.monotonic()
                if now >= next_heartbeat and not (a.drop_heartbeat and sent_at is not None):
                    hostseq += 1
                    send(0x6a0+uid, b'JG1\x01'+struct.pack('<I', hostseq))
                    next_heartbeat = now + .02
                if sent_at is not None:
                    if a.stop_after_ms is not None and not stopped and (now-sent_at)*1000 >= a.stop_after_ms:
                        send(0x680+uid, b''); stopped = True
                    if now-sent_at > .65 and not repeated and not a.drop_heartbeat:
                        send(0x670+uid, pulse)  # replay must never restart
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
                if ident not in (0x2b0+uid, 0x2d0+uid, 0x690+uid, 0x6d0+uid, 0x6e0+uid):
                    continue
                assert m.is_fd and m.bitrate_switch and not m.is_extended_id
                d = bytes(m.data)
                entry = {'t': now-start, 'id': hex(ident), 'hex': d.hex()}
                if ident == 0x2b0+uid:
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
                                 rpm=[m1/1000, m2/1000], flags=flags, validity=validity, errors=errors)
                    states.append(state)
                    if sent_at is None:
                        assert not flags & 1, 'Unexpected output before START'
                    assert errors == 0 and validity & 25 == 25, 'Invalid sensors'
                    assert max(abs(m1), abs(m2)) < 1500000, 'Excess rotor speed'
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
                    pulse = struct.pack('<QIhBB', boot, hostseq, a.current,
                                        1 if a.mode == 'wheel' else 2, a.duration_ms//10)
                    send(0x670+uid, pulse)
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
    summary = dict(mode=a.mode, current=a.current, duration_ms=a.duration_ms,
        boot=boot, info=info, states=len(states), diagnostics=len(diagnostics),
        sequence_gaps=sequence_gaps, error_frames=error_frames,
        angle_start=states[0]['angle'], angle_end=states[-1]['angle'],
        angle_min=min(s['angle'] for s in states), angle_max=max(s['angle'] for s in states),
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


if __name__ == '__main__':
    main()
