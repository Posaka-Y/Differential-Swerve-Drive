"""F405 ODOM/IMU live graphs, CAN raw log and decoded sensor-v2 log.

Sends only bench subscription 0x6B4 (OD2); no motor/zero/Flash commands.
Examples:
  python tools/odom/can_viewer.py --interface slcan --port COM11 --output .local/firmware/can-view/run01
  python tools/odom/can_viewer.py --interface gs_usb --serial SERIAL --output .local/firmware/can-view/run02
  python tools/odom/can_viewer.py --replay decoded.jsonl
"""
import argparse
import json
import math
import multiprocessing as mp
import hashlib
import queue
import struct
import threading
import time
from collections import deque
from pathlib import Path
from sensor_v2 import Decoder


class Transport:
    def __init__(self, args):
        self.kind = args.interface
        self.subscription_flags = 3 if args.raw_imu_hz == 50 else 1
        if self.kind == 'slcan':
            import can
            self.can = can
            self.bus = can.Bus(interface='slcan', channel=args.port, bitrate=1000000, sleep_after_open=.1, timeout=.01)
        else:
            import can
            import libusb_package
            from usb.backend import libusb1
            from gs_usb.gs_usb import GsUsb
            from gs_usb.gs_usb_frame import GsUsbFrame, GS_USB_NONE_ECHO_ID
            from gs_usb.constants import GS_CAN_MODE_ONE_SHOT
            if not libusb1.get_backend(find_library=libusb_package.find_library):
                raise RuntimeError('libusb backend not available')
            devices = [d for d in GsUsb.scan() if not args.serial or d.gs_usb.serial_number == args.serial]
            if len(devices) != 1:
                raise RuntimeError(f'Expected one selected CANable, found {len(devices)}')
            self.bus = devices[0]
            self.frame, self.no_echo = GsUsbFrame, GS_USB_NONE_ECHO_ID
            timing = can.BitTiming.from_sample_point(f_clock=self.bus.device_capability.fclk_can, bitrate=1000000, sample_point=75)
            self.bus.set_timing(1, timing.tseg1-1, timing.tseg2, timing.sjw, timing.brp)
            self.bus.start(flags=GS_CAN_MODE_ONE_SHOT)

    def subscribe(self, seq):
        data = b'OD2' + bytes([self.subscription_flags]) + struct.pack('<I', seq & 0xffffffff)
        if self.kind == 'slcan':
            self.bus.send(self.can.Message(arbitration_id=0x6b4, is_extended_id=False, data=data), timeout=.1)
        else:
            if not self.bus.send(self.frame(can_id=0x6b4, data=list(data))):
                raise RuntimeError('CAN subscription transmit failed')

    def recv(self):
        if self.kind == 'slcan':
            f = self.bus.recv(.005)
            if f is None:
                return None
            return f.arbitration_id, bytes(f.data), f.is_error_frame, f.is_extended_id or f.is_remote_frame or f.is_fd
        f = self.frame()
        if not self.bus.read(f, timeout_ms=5) or f.echo_id != self.no_echo:
            return None
        return f.arbitration_id, bytes(f.data[:f.can_dlc]), f.is_error_frame, f.is_extended_id or f.is_remote_frame

    def close(self):
        self.bus.shutdown() if self.kind == 'slcan' else self.bus.stop()


def acquire(args, events, stop):
    decoder, bus, failure = Decoder(), None, None
    started = time.perf_counter()
    max_between_reads_s = max_read_duration_s = 0.
    try:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output/'session.json').write_text(json.dumps(dict(interface=args.interface, port=args.port, serial=args.serial, started_unix_ns=time.time_ns(), raw_imu_hz=args.raw_imu_hz, host_clock='perf_counter / QueryPerformanceCounter on Windows', viewer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), decoder_sha256=hashlib.sha256(Path(__file__).with_name('sensor_v2.py').read_bytes()).hexdigest(), purpose='sensor bench; estimator source is reported by pose flags; nominal geometry'), indent=2), encoding='utf-8')
        with (args.output/'raw-can.jsonl').open('x', encoding='utf-8') as raw, (args.output/'decoded.jsonl').open('x', encoding='utf-8') as decoded:
            bus = Transport(args)
            drain = time.perf_counter() + .65
            while time.perf_counter() < drain and not stop.is_set():
                bus.recv()
            started = time.perf_counter()
            next_request, seq, last_flush = started, 0, started
            previous_read_end = started
            while not stop.is_set() and (not args.seconds or time.perf_counter()-started < args.seconds):
                now = time.perf_counter()
                if now >= next_request:
                    seq += 1
                    bus.subscribe(seq)
                    raw.write(json.dumps(dict(host_s=now, direction='tx', id='0x6b4', data=(b'OD2\x01'+struct.pack('<I',seq & 0xffffffff)).hex()))+'\n')
                    next_request = now + .1
                read_start = time.perf_counter()
                between_reads = read_start - previous_read_end
                frame = bus.recv()
                stamp = time.perf_counter()
                previous_read_end = stamp
                max_between_reads_s = max(max_between_reads_s, between_reads)
                max_read_duration_s = max(max_read_duration_s, stamp-read_start)
                if frame:
                    rid, data, error, unsupported = frame
                    raw.write(json.dumps(dict(host_s=stamp, read_start_host_s=read_start,
                                              between_reads_s=between_reads, direction='rx', id=hex(rid), data=data.hex(), error=error, unsupported=unsupported))+'\n')
                    if error:
                        decoder.errors['can_error'] += 1
                    elif not unsupported:
                        record = decoder.feed(rid, data, stamp)
                        if record:
                            decoded.write(json.dumps(record)+'\n')
                            events.put(record)
                if now - last_flush >= .5:
                    raw.flush(); decoded.flush(); last_flush = now
                    events.put(dict(stats=decoder.summary()))
    except Exception as exc:
        failure = str(exc)
        events.put(dict(error=failure))
    finally:
        if bus:
            bus.close()
        summary = dict(decoder.summary(), duration_s=time.perf_counter()-started, failure=failure,
                       max_between_reads_s=max_between_reads_s, max_read_duration_s=max_read_duration_s)
        if args.output.is_dir():
            (args.output/'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        events.put(dict(finished=summary))


def replay(args, events, stop):
    try:
        first = None
        start = time.perf_counter()
        with args.replay.open(encoding='utf-8') as handle:
            for line in handle:
                record = json.loads(line)
                if first is None:
                    first = record['host_s']
                wait = (record['host_s']-first)/args.replay_speed - (time.perf_counter()-start)
                if stop.wait(max(0, wait)):
                    return
                events.put(dict(record, host_s=time.perf_counter()))
        events.put(dict(finished='Replay complete; no CAN connection'))
    except Exception as exc:
        events.put(dict(error=str(exc)))


def show(args, events, stop, worker):
    import tkinter as tk
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    root = tk.Tk()
    root.title('ODOM + IMU | '+('FILE REPLAY' if args.replay else 'LIVE CAN 1 Mbps'))
    root.geometry('1250x880')
    body_text = tk.StringVar(value='Body state: waiting for valid pose...')
    tk.Label(root,textvariable=body_text,anchor='w',justify='left',font=('Consolas',13,'bold')).pack(fill='x')
    status = tk.StringVar(value='Waiting for sensor packets...')
    tk.Label(root, textvariable=status, anchor='w', justify='left', font=('Consolas', 10)).pack(fill='x')
    fig = Figure(figsize=(12, 7.5), tight_layout=True)
    axes = fig.subplots(3, 2).ravel()
    titles = [('Raw wheel counts relative to display start', 'count', ['J4', 'J5', 'J6']),
              ('Body velocity: nominal geometry', 'm/s', ['forward vx', 'left vy', '|v|']),
              ('Yaw rates: estimate / gyro / independent wheels', 'deg/s', ['estimated yaw', '-gyro Z - bias', 'wheel-only (100ms)']),
              ('Raw sensor gyro XYZ', 'deg/s', ['X', 'Y', 'Z']),
              ('Raw sensor accel XYZ (gravity included)', 'm/s2', ['X', 'Y', 'Z']),
              ('Body centre position + heading (boot origin)', 'mm', ['forward X', 'left Y'])]
    lines, history = [], []
    for ax, (title, unit, labels) in zip(axes, titles):
        ax.set_title(title, fontsize=10); ax.set_ylabel(unit); ax.set_xlabel('Host time (s)')
        ax.grid(alpha=.25)
        group = [ax.plot([], [], label=name, lw=1)[0] for name in labels]
        ax.legend(loc='upper left', fontsize=8)
        lines.append(group)
        history.append([deque(maxlen=10000) for _ in labels])
    theta_axis=axes[5].twinx()
    theta_axis.set_ylabel('theta (deg)',color='C3')
    theta_line=theta_axis.plot([],[],color='C3',ls='--',label='theta')[0]
    theta_axis.legend(loc='upper right',fontsize=8)
    theta_history=deque(maxlen=10000)
    canvas = FigureCanvasTkAgg(fig, master=root)
    canvas.get_tk_widget().pack(fill='both', expand=True)
    latest, generations = {}, {}
    origin, stats, message = None, {}, ''
    wheel_window=deque()
    t0 = time.perf_counter()

    def push(panel, index, t, value):
        history[panel][index].append((t, value))

    def update():
        nonlocal origin, stats, message
        for _ in range(10000):
            try:
                record = events.get_nowait()
            except queue.Empty:
                break
            if 'stats' in record:
                stats = record['stats']; continue
            if 'error' in record:
                message = 'ERROR: '+record['error']; continue
            if 'finished' in record:
                message = 'Acquisition stopped; subscription expires within 500ms'; continue
            rid, v = record['id'], record['value']
            generation = (record['boot'], record['frame_epoch'], record['config_revision'])
            if rid in generations and generations[rid] != generation:
                for group in history:
                    for series in group:
                        series.append((record['host_s']-t0, math.nan))
                theta_history.append((record['host_s']-t0,math.nan))
                origin = None
                latest.clear()
                wheel_window.clear()
                message = 'Device generation changed; graph break inserted'
            generations[rid] = generation
            latest[rid] = record
            t = record['host_s'] - t0
            if rid == '0x344':
                if origin is None:
                    origin = v['counts']
                for i in range(3):
                    push(0, i, t, v['counts'][i]-origin[i])
                wheel_window.append((record['capture_us'],v['counts']))
                while len(wheel_window)>1 and wheel_window[1][0]<=record['capture_us']-100000:
                    wheel_window.popleft()
                old_us,old_counts=wheel_window[0];dt=(record['capture_us']-old_us)/1e6
                if .08<=dt<=.13:
                    rate=-(v['counts'][1]+v['counts'][2]-old_counts[1]-old_counts[2])*(58*180/(8192*160))/dt
                    push(2,2,t,rate)
            elif rid == '0x304':
                valid = v['validity'] == 63
                for i, key in enumerate(('vx_mps', 'vy_mps')):
                    push(1, i, t, v[key] if valid else math.nan)
                push(1,2,t,math.hypot(v['vx_mps'],v['vy_mps']) if valid else math.nan)
                theta_history.append((t,v['yaw_deg'] if valid else math.nan))
                push(2, 0, t, v['yaw_degps'] if valid else math.nan)
                for i, key in enumerate(('x_mm', 'y_mm')):
                    push(5, i, t, v[key] if valid else math.nan)
            elif rid == '0x314':
                valid = v['validity'] == 127
                for i in range(3):
                    push(3, i, t, v['gyro_degps'][i] if valid else math.nan)
                    push(4, i, t, v['accel_mps2'][i] if valid else math.nan)
                quality = latest.get('0x354')
                bias = quality['value']['bias_degps'] if quality and record['host_s']-quality['host_s'] < .5 and quality['value']['flags'] & 4 else None
                push(2, 1, t, -v['gyro_degps'][2]-bias if valid and bias is not None else math.nan)
        now = time.perf_counter()
        pose_record=latest.get('0x304')
        if pose_record and now-pose_record['host_s']<=.1 and pose_record['value']['validity']==63:
            v=pose_record['value']
            body_text.set(f"BODY  x={v['x_mm']:+9.1f} mm   y={v['y_mm']:+9.1f} mm   theta={v['yaw_deg']:+9.3f} deg\n"
                          f"vx={v['vx_mps']:+7.3f} m/s   vy={v['vy_mps']:+7.3f} m/s   |v|={math.hypot(v['vx_mps'],v['vy_mps']):7.3f} m/s   omega={v['yaw_degps']:+8.3f} deg/s")
        else:body_text.set('BODY state: MISSING / STALE / INVALID (no current estimate shown)')
        while theta_history and theta_history[0][0]<now-t0-args.window:theta_history.popleft()
        theta_line.set_data([p[0] for p in theta_history],[p[1] for p in theta_history])
        theta_axis.relim();theta_axis.autoscale_view(scalex=False)
        for ax, group, traces in zip(axes, lines, history):
            for line, series in zip(group, traces):
                while series and series[0][0] < now-t0-args.window:
                    series.popleft()
                line.set_data([x[0] for x in series], [x[1] for x in series])
            ax.relim(); ax.autoscale_view(scalex=False)
            ax.set_xlim(max(0, now-t0-args.window), max(args.window, now-t0))
        ages = []
        for rid, limit in [('0x304', .1), ('0x314', .1), ('0x344', .4), ('0x324', .5), ('0x354', .5)]:
            record = latest.get(rid)
            age = now-record['host_s'] if record else None
            ages.append(rid+(' MISSING' if age is None else f' {age*1000:.0f}ms'+(' STALE' if age > limit else '')))
        health = latest.get('0x324', {}).get('value', {})
        quality = latest.get('0x354', {}).get('value', {})
        source='wheel + gyro' if latest.get('0x304',{}).get('value',{}).get('flags',0)&2 else 'wheel-only'
        status.set(' | '.join(ages)+'\n'+f'Nominal geometry; {source} | health={health.get("errors", "?")} rejected={quality.get("rejected", "?")} bias={quality.get("bias_degps", "?")} deg/s\n'+f'gaps={stats.get("sequence_gaps", {})} decode={stats.get("errors", {})} | {message}')
        canvas.draw_idle()
        root.after(150, update)

    def close():
        stop.set()
        worker.join(timeout=2)
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    root.after(100, update)
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--interface', choices=['slcan', 'gs_usb'], default='slcan')
    p.add_argument('--port')
    p.add_argument('--serial')
    p.add_argument('--raw-imu-hz',type=int,choices=(10,50),default=10,
                   help='Bit-exact IMU stream; 50 is diagnostic high-bandwidth mode (config3+)')
    p.add_argument('--output', type=Path)
    p.add_argument('--seconds', type=float, default=0)
    p.add_argument('--window', type=float, default=30)
    p.add_argument('--no-gui', action='store_true')
    p.add_argument('--strict',action='store_true',help='Finite capture fails validation on missing streams, decode/gap errors or estimator faults')
    p.add_argument('--replay', type=Path)
    p.add_argument('--replay-speed', type=float, default=1)
    args = p.parse_args()
    if not math.isfinite(args.seconds) or args.seconds < 0 or not math.isfinite(args.window) or args.window <= 0 or not math.isfinite(args.replay_speed) or args.replay_speed <= 0:
        p.error('Invalid duration/window/replay speed')
    if not args.replay and (not args.output or (args.interface == 'slcan' and not args.port)):
        p.error('Live acquisition requires --output and --port for slcan')
    if args.output and args.output.exists():
        p.error('Output already exists; use a new run name')
    if args.no_gui and not args.replay and not args.seconds:
        p.error('Headless live capture requires finite --seconds')
    context = mp.get_context('spawn')
    events, stop = context.Queue(), context.Event()
    worker = context.Process(target=replay if args.replay else acquire, args=(args, events, stop), daemon=True)
    worker.start()
    if args.no_gui:
        summary = None
        try:
            while worker.is_alive() or not events.empty():
                try:
                    event = events.get(timeout=.2)
                except queue.Empty:
                    continue
                if 'error' in event or 'finished' in event:
                    print(json.dumps(event, ensure_ascii=False), flush=True)
                if 'finished' in event:
                    summary = event['finished']
        finally:
            stop.set(); worker.join(timeout=2)
        if isinstance(summary, dict) and (summary['failure'] or not summary['samples']):
            raise SystemExit(1)
        if args.strict and isinstance(summary,dict):
            required={'0x304','0x314','0x324','0x344','0x354'}
            if (summary.get('ident') or {}).get('config',0)>=3:required.add('0x364')
            latest=summary.get('latest',{})
            if (not required.issubset(summary['samples']) or any(summary['errors'].values())
                or any(summary['sequence_gaps'].values()) or not summary['ident'] or summary['ident']['selftest']
                or latest.get('0x304',{}).get('validity')!=63 or latest.get('0x314',{}).get('validity')!=127
                or latest.get('0x324',{}).get('errors',1) or latest.get('0x354',{}).get('rejected',1)):
                raise SystemExit(2)
    else:
        show(args, events, stop, worker)


if __name__ == '__main__':
    main()
