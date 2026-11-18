"""RobStride official AT USB-CAN: read-only probe and bounded swing trajectory.

Reference: https://github.com/RobStride/Python_Sample
           https://github.com/RobStride/CAN-USB-data-conversion
The run action requires explicit model, electrical/mechanical limits and --execute.
"""
import argparse
import csv
import json
import math
import struct
import sys
import time
from pathlib import Path

# Units used in every log: angles rad at the motor-REPORTED output shaft
# (swing angle = (reported-origin)/(direction*ratio)), velocities rad/s,
# accelerations rad/s^2, current_a = filtered q-axis current iqf [A],
# fb_torque_nm = feedback-frame torque estimate [Nm], temperatures degC.
# Only these frame types may be sent: 3 enable, 4 disable, 17 read, 18 RAM write.
# Never 6 (set zero), 7 (change ID), 22 (save to Flash) or baud/protocol changes.
ALLOWED_KINDS = frozenset({3, 4, 17, 18})
MAX_CURRENT_A = 2.0  # raising this requires explicit user agreement
# Type-2 feedback ranges (position rad, velocity rad/s, torque Nm). Source:
# docs.rs robstride 0.3.6 robstride02.rs LIMITS. Position scale cross-checked
# against float 0x7019 in raw/motor-fixture-25deg-01 (mean diff 0.016 deg);
# velocity/torque scales NOT independently verified.
FEEDBACK_SCALE = {'rs-02': (4*math.pi, 44., 17.)}
# Temporary RAM-only gain experiment whitelist: name -> (index, baseline key).
# Speed-filter gain is excluded: vendor/crate sources disagree on its index.
GAIN_REGISTERS = {'loc_kp': (0x701E, 'position_kp'),
                  'spd_kp': (0x701F, 'velocity_kp'),
                  'spd_ki': (0x7020, 'velocity_ki')}
GAIN_RATIO_LIMITS = (.5, 1.6)  # allowed value/baseline per experiment
READ_GAINS = [('position_kp', 0x701E), ('velocity_kp', 0x701F), ('velocity_ki', 0x7020),
              ('velocity_filter', 0x7021), ('pp_velocity_max', 0x7024),
              ('pp_acceleration', 0x7025)]


def decode_feedback(payload, model, can_id=None):
    """Type-2 reply payload -> engineering units, or None if scale unknown."""
    scale = FEEDBACK_SCALE.get(model)
    if scale is None or payload is None or len(payload) != 8:
        return None
    raw = struct.unpack('>4H', payload)
    def unit(x, span):
        return (x-32767.5)/32767.5*span
    result = {'fb_position_rad': unit(raw[0], scale[0]),
              'fb_velocity_radps': unit(raw[1], scale[1]),
              'fb_torque_nm': unit(raw[2], scale[2]),
              'fb_temperature_c': raw[3]/10}
    if can_id is not None:
        result.update(fb_mode=(can_id >> 22) & 3, fb_fault_bits=(can_id >> 16) & 0x3F)
    return result


def parse_gain_overrides(items, baseline):
    """'spd_kp=7.5' strings -> {name: value}, bounded relative to baseline."""
    result = {}
    for item in items or []:
        name, separator, text = item.partition('=')
        if not separator or name not in GAIN_REGISTERS:
            raise ValueError(f'Unknown gain override {item!r}; allowed {sorted(GAIN_REGISTERS)}')
        if name in result:
            raise ValueError(f'Duplicate gain override {name}')
        value = float(text)
        base = float(baseline[GAIN_REGISTERS[name][1]])
        low, high = GAIN_RATIO_LIMITS
        if not (math.isfinite(value) and math.isfinite(base) and base > 0
                and low <= value/base <= high):
            raise ValueError(f'{name}={value} outside {low}..{high} x baseline {base}')
        result[name] = value
    return result


def restore_gains(bus, baseline, names):
    """Write baseline values back (RAM only) and verify by readback."""
    report = {}
    for name in names:
        parameter, key = GAIN_REGISTERS[name]
        expected = float(baseline[key])
        try:
            bus.write(parameter, expected)
            value = bus.read(parameter)
            report[name] = {'expected': expected, 'readback': value,
                            'ok': math.isclose(value, expected, rel_tol=1e-4, abs_tol=1e-6)}
        except Exception as exc:  # keep trying the remaining gains
            report[name] = {'expected': expected, 'error': str(exc), 'ok': False}
    return report


def restore_marker(output):
    """Sentinel beside run folders (e.g. raw/) that blocks new starts."""
    return Path(output).parent/'GAIN_RESTORE_REQUIRED.json'


def confirm_disabled(bus):
    """Bounded idempotent retries; gate restoration on an actual mode-0 ACK."""
    state = {'confirmed': False}
    for attempt in range(1, 4):
        try:
            bus.exchange(4)
            can_id = getattr(bus, 'last_can_id', None)
            mode = None if can_id is None else (can_id >> 22) & 3
            state = {'reply_can_id': None if can_id is None else hex(can_id),
                     'mode': mode, 'attempts': attempt, 'confirmed': mode == 0}
            try:
                state['current_a'] = bus.read(0x701A)
            except Exception as exc:
                state['current_error'] = str(exc)
            if state['confirmed']:
                return state
        except Exception as exc:
            state = {'confirmed': False, 'attempts': attempt, 'error': str(exc)}
    return state


def frame(can_id, data):
    if not 0 <= can_id < 1 << 29 or len(data) > 8:
        raise ValueError('Invalid CAN frame')
    return b'AT'+struct.pack('>I', (can_id << 3) | 4)+bytes([len(data)])+data+b'\r\n'


def extract(buffer):
    """Preserve incomplete frames, resynchronize after noise/AT text replies."""
    result = []
    while True:
        start = buffer.find(b'AT')
        if start < 0:
            buffer[:] = b'A' if buffer.endswith(b'A') else b''
            break
        del buffer[:start]
        if len(buffer) < 7:
            break
        size = buffer[6]
        if size > 8:
            del buffer[0]
            continue
        end = 9+size
        if len(buffer) < end:
            break
        if buffer[end-2:end] != b'\r\n':
            del buffer[0]
            continue
        encoded = struct.unpack('>I', buffer[2:6])[0]
        if encoded & 7 == 4:
            result.append((encoded >> 3, bytes(buffer[7:7+size])))
        del buffer[:end]
    return result


def trajectory(amplitude, vmax, amax, hz):
    """Rest-to-rest quintic legs, analytically bounded speed/acceleration.

    s(u)=10u^3-15u^4+6u^5; max s'=1.875; max |s''|=10/sqrt(3).
    Each leg starts/ends with zero velocity AND zero acceleration.
    """
    if not all(math.isfinite(x) and x > 0 for x in (amplitude, vmax, amax, hz)):
        raise ValueError('Positive finite settings required')
    step = 1/hz
    result = []
    t = 0.

    def hold(q, duration, label):
        nonlocal t
        for _ in range(round(duration*hz)):
            result.append((t, label, q, 0., 0.))
            t += step

    hold(0., 2, 'initial_hold')
    for index, (q0, q1) in enumerate(zip((0., amplitude, 0., -amplitude),
                                        (amplitude, 0., -amplitude, 0.))):
        distance = abs(q1-q0)
        duration = max(1.875*distance/vmax, math.sqrt(10/math.sqrt(3)*distance/amax))
        n = max(1, math.ceil(duration*hz))
        duration = n/hz
        for k in range(1, n+1):
            u = k/n
            s = 10*u**3-15*u**4+6*u**5
            ds = 30*u*u*(1-u)**2
            dds = 60*u-180*u*u+120*u**3
            result.append((t, f'leg_{index+1}', q0+(q1-q0)*s,
                           (q1-q0)*ds/duration, (q1-q0)*dds/duration**2))
            t += step
        hold(q1, 1 if index < 3 else 2, f'hold_{index+1}')
    return result


def probe(args):
    import serial
    args.output.mkdir(parents=True, exist_ok=False)
    responses = {}
    with (args.output/'transport.jsonl').open('w', encoding='utf-8') as log:
        def record(direction, data):
            log.write(json.dumps({'host_monotonic_ns': time.monotonic_ns(),
                                  'host_perf_counter_ns': time.perf_counter_ns(),
                                  'host_unix_ns': time.time_ns(),
                                  'direction': direction, 'hex': data.hex()})+'\n')
            log.flush()

        with serial.Serial(args.port, args.baud, timeout=.02, write_timeout=.5) as port:
            pending = bytearray()
            # No ENABLE, DISABLE, zeroing, mode writes, baud changes or saved parameters.
            for device in args.ids:
                values = {}
                for parameter, name in [(0x7005, 'run_mode'), (0x7019, 'position_rad'),
                                        (0x701B, 'velocity_radps'), (0x701C, 'vbus_v')]:
                    packet = frame((17 << 24) | (0xFF << 8) | device,
                                   struct.pack('<HHI', parameter, 0, 0))
                    port.write(packet)
                    record('tx', packet)
                    deadline = time.monotonic()+.15
                    matched = False
                    while time.monotonic() < deadline:
                        chunk = port.read(port.in_waiting or 1)
                        if chunk:
                            record('rx', chunk)
                            pending.extend(chunk)
                        for can_id, data in extract(pending):
                            kind, source, host = can_id >> 24, (can_id >> 8) & 255, can_id & 255
                            if kind == 21:
                                raise RuntimeError(f'Motor fault frame: {can_id:x} {data.hex()}')
                            if (kind == 17 and source == device and host == 255 and len(data) == 8
                                    and struct.unpack_from('<H', data)[0] == parameter):
                                value = data[4] if parameter == 0x7005 else struct.unpack_from('<f', data, 4)[0]
                                if not math.isfinite(value):
                                    raise RuntimeError('Non-finite motor readback')
                                values[name] = value
                                matched = True
                        if matched:
                            break
                    if not values:
                        break
                if values:
                    responses[device] = values
    summary = {'port': args.port, 'baud': args.baud, 'motors': responses,
               'scope': 'Parameter reads only. Model, shaft ratio and motion permission unverified.'}
    (args.output/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary, indent=2))
    if not responses:
        raise SystemExit('No motor response: check motor power, DIP/AT mode, CAN and baud')


def return_trajectory(start, vmax, amax, hz=50):
    """One smooth move from measured relative position to saved fixture zero."""
    duration = max(1/hz, 1.875*abs(start)/vmax,
                   math.sqrt(10/math.sqrt(3)*abs(start)/amax))
    n = math.ceil(duration*hz)
    duration = n/hz
    rows = [(k/hz, 'return_initial_hold', start, 0., 0.) for k in range(hz)]
    for k in range(1, n+1):
        u = k/n
        s = 10*u**3-15*u**4+6*u**5
        rows.append((len(rows)/hz, 'return_to_zero', start*(1-s),
                     -start*30*u*u*(1-u)**2/duration,
                     -start*(60*u-180*u*u+120*u**3)/duration**2))
    rows += [(len(rows)/hz+k/hz, 'zero_hold', 0., 0., 0.) for k in range(2*hz)]
    return rows


def pp_trajectory(amplitude, vmax, amax, hz=50):
    """Expected internal PP trapezoid/triangle; endpoint is sent once per leg."""
    rows = []
    def hold(q, seconds, label):
        for _ in range(round(seconds*hz)):
            rows.append((len(rows)/hz, label, q, 0., 0.))
    hold(0., 2, 'initial_hold')
    for index, (q0, q1) in enumerate(zip((0., amplitude, 0., -amplitude),
                                        (amplitude, 0., -amplitude, 0.))):
        distance = abs(q1-q0)
        sign = 1 if q1>q0 else -1
        ta = min(vmax/amax, math.sqrt(distance/amax))
        peak = amax*ta
        cruise = max(0., (distance-amax*ta*ta)/peak)
        duration = 2*ta+cruise
        for k in range(math.ceil(duration*hz)):
            t = k/hz
            if t<ta:
                d=.5*amax*t*t;v=amax*t;a=amax
            elif t<ta+cruise:
                d=.5*amax*ta*ta+peak*(t-ta);v=peak;a=0.
            else:
                remain=max(0.,duration-t)
                d=distance-.5*amax*remain*remain;v=amax*remain;a=-amax
            rows.append((len(rows)/hz,f'leg_{index+1}',q0+sign*d,sign*v,sign*a))
        hold(q1,1 if index<3 else 2,f'hold_{index+1}')
    return rows


class MotorLink:
    def __init__(self, args, log):
        import serial
        self.port = serial.Serial(args.port, args.baud, timeout=.005, write_timeout=.1)
        self.device = args.motor_id
        self.pending = bytearray()
        self.log = log
        self.last_can_id = None

    def event(self, **values):
        self.log.write(json.dumps(dict(host_monotonic_ns=time.monotonic_ns(),
                                      host_perf_counter_ns=time.perf_counter_ns(),
                                      host_unix_ns=time.time_ns(), **values))+'\n')
        self.log.flush()

    def send(self, kind, data=b'\0'*8):
        if kind not in ALLOWED_KINDS:
            raise ValueError(f'Frame type {kind} is not permitted by this bench tool')
        packet = frame((kind << 24) | (255 << 8) | self.device, data)
        self.event(direction='tx', kind=kind, hex=packet.hex())
        self.port.write(packet)

    def exchange(self, kind, data=b'\0'*8, parameter=None):
        self.send(kind, data)
        deadline = time.monotonic()+.15
        while time.monotonic() < deadline:
            chunk = self.port.read(self.port.in_waiting or 1)
            if chunk:
                self.event(direction='rx', hex=chunk.hex())
                self.pending.extend(chunk)
            for can_id, payload in extract(self.pending):
                source = (can_id >> 8) & 255
                reply = can_id >> 24
                if source != self.device or can_id & 255 != 255:
                    continue
                if reply == 21 or (reply == 2 and (can_id >> 16) & 0x3F):
                    raise RuntimeError(f'Motor fault: {can_id:x} {payload.hex()}')
                if parameter is not None:
                    if reply == 17 and len(payload) == 8 and struct.unpack_from('<H', payload)[0] == parameter:
                        self.last_can_id = can_id
                        return payload
                elif reply == 2 and len(payload) == 8:
                    self.last_can_id = can_id
                    return payload
        raise TimeoutError(f'No matching motor response for type {kind}')

    def read(self, parameter, integer=False):
        p = self.exchange(17, struct.pack('<HHI', parameter, 0, 0), parameter)
        value = p[4] if integer else struct.unpack_from('<f', p, 4)[0]
        if not math.isfinite(value):
            raise RuntimeError('Non-finite readback')
        return value

    def write(self, parameter, value, integer=False):
        data = struct.pack('<HH', parameter, 0)
        data += struct.pack('<I' if integer else '<f', value)
        return self.exchange(18, data)


def run(args):
    """One finite, relative-to-current swing; never save zero/settings to Flash."""
    stop_file = args.output.parent/'STOP_REQUESTED'
    if stop_file.exists():
        raise RuntimeError('External stop remains latched; explicit re-arm required')
    numeric = (args.ratio, args.current_limit, args.travel_deg, args.amplitude_deg, args.vmax, args.amax)
    if not all(math.isfinite(v) and v > 0 for v in numeric):
        raise ValueError('Positive finite settings required')
    clearance=getattr(args,'clearance_scan',False)
    if clearance and (args.vmax>.1 or args.amax>.1 or args.current_limit>2 or args.travel_deg>62 or not args.origin_json or args.profile!='csp'):
        raise ValueError('Clearance scan requires saved zero, CSP, <=0.1rad/s, <=0.1rad/s2, <=2A and <=62deg guard')
    if args.amplitude_deg > args.travel_deg or args.amplitude_deg > (60 if clearance else 30):
        raise ValueError('Amplitude exceeds declared travel or initial-test 30 degree cap')
    if args.vmax > .2 or args.amax > .2:
        raise ValueError('Initial test limited to 0.2 rad/s and 0.2 rad/s^2 at swing shaft')
    motor_speed_limit = args.motor_speed_limit if args.motor_speed_limit is not None else args.vmax
    if clearance and motor_speed_limit>.1:raise ValueError('Clearance motor speed ceiling is0.1rad/s')
    if not math.isfinite(motor_speed_limit) or not args.vmax <= motor_speed_limit <= .2:
        raise ValueError('Motor speed limit must be between trajectory vmax and 0.2 rad/s')
    if not 1 <= args.motor_id <= 255 or not args.execute:
        raise ValueError('Valid motor ID and --execute required')
    if args.current_limit > MAX_CURRENT_A:
        raise ValueError(f'Current limit above {MAX_CURRENT_A} A needs explicit user agreement')
    profile = getattr(args, 'profile', 'csp')
    hz = getattr(args, 'control_hz', 50)
    telemetry = getattr(args, 'telemetry', 'full')
    if hz not in (50, 100) or telemetry not in ('full', 'lean'):
        raise ValueError('control_hz must be 50/100 and telemetry full/lean')
    if profile == 'pp' and args.return_only:
        raise ValueError('Use CSP for explicit low-speed return')
    baseline = None
    gain_overrides = {}
    if getattr(args, 'temp_gain', None):
        if not getattr(args, 'gain_baseline', None):
            raise ValueError('--temp-gain requires --gain-baseline (read-only gain JSON)')
        if args.return_only or args.amplitude_deg > 5:
            raise ValueError('Temporary gain experiments are limited to swings of <=5 deg')
        baseline = json.loads(args.gain_baseline.read_text())
        gain_overrides = parse_gain_overrides(args.temp_gain, baseline)
    if restore_marker(args.output).exists():
        raise RuntimeError(f'{restore_marker(args.output)} exists: run restore-gains first')
    rows = (pp_trajectory if profile=='pp' else trajectory)(math.radians(args.amplitude_deg), args.vmax, args.amax, hz)
    duration = len(rows)/hz
    if duration > (180 if clearance else min(64, 1700/args.capture_hz-2)):
        raise ValueError('Sequence exceeds MCU capture duration with 2s margin')
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/'settings.json').write_text(json.dumps(vars(args), default=str, indent=2)+'\n')
    gains_modified = False
    gains_restored = True
    with (args.output/'motor.jsonl').open('w') as log:
        bus = MotorLink(args, log)
        enabled = False
        try:
            bus.event(units={'angle': 'rad, motor-reported output shaft', 'velocity': 'rad/s',
                             'acceleration': 'rad/s^2', 'current_a': 'A, filtered q-axis iqf',
                             'fb_torque_nm': 'Nm, feedback estimate (scale unverified)'},
                      control_hz=hz, telemetry=telemetry)
            positions = []
            for _ in range(4):
                positions.append(bus.read(0x7019))
                time.sleep(.1)
            q0 = positions[-1]
            initial_position = q0
            if max(positions)-min(positions) > .005:
                raise RuntimeError('Position is not stationary before mode switch')
            if args.origin_json:
                origin = json.loads(args.origin_json.read_text())
                if origin['motor_id'] != args.motor_id or origin['model'] != args.model:
                    raise RuntimeError('Origin record does not match motor')
                if abs(q0-origin['position_rad']) > .005 and not args.return_only:
                    raise RuntimeError('Motor is not at saved fixture zero; align before enabling')
                q0 = origin['position_rad']
            if args.return_only:
                if not args.origin_json:
                    raise RuntimeError('Return requires a saved fixture zero')
                relative = (initial_position-q0)/(args.direction*args.ratio)
                if abs(relative) > math.radians(args.travel_deg):
                    raise RuntimeError('Current position is outside declared return travel')
                # Preserve the original slow default; batch tests explicitly use
                # .02 rad/s after successful loaded 2A operation.
                return_speed = getattr(args, 'return_speed', .005)
                if not 0 < return_speed <= .05:
                    raise ValueError('Return speed must be 0..0.05 rad/s')
                rows = return_trajectory(relative, min(args.vmax, return_speed), args.amax, hz)
                if len(rows)/hz > min(64, 1700/args.capture_hz-2):
                    raise RuntimeError('Return exceeds capture duration')
            bus.exchange(4)  # disable before mode/configuration changes
            mode = 1 if profile=='pp' else 5
            bus.write(0x7005, mode, integer=True)
            if bus.read(0x7005, integer=True) != mode:
                raise RuntimeError('Position mode not supported/read back')
            bus.write(0x7018, args.current_limit)
            bus.write(0x7017, motor_speed_limit*args.ratio)
            for parameter, expected in [(0x7018, args.current_limit), (0x7017, motor_speed_limit*args.ratio)]:
                if not math.isclose(bus.read(parameter), expected, rel_tol=1e-4, abs_tol=1e-5):
                    raise RuntimeError(f'Limit readback mismatch: {parameter:x}')
            if profile=='pp':
                for parameter, expected in [(0x7024,args.vmax*args.ratio),(0x7025,args.amax*args.ratio)]:
                    bus.write(parameter,expected)
                    if not math.isclose(bus.read(parameter),expected,rel_tol=1e-4,abs_tol=1e-5):
                        raise RuntimeError('PP limit readback mismatch')
            if gain_overrides:
                # Refuse if the drive is not at the recorded baseline (e.g. an
                # earlier restore failed); only then mark gains as ours to restore.
                for name in gain_overrides:
                    parameter, key = GAIN_REGISTERS[name]
                    live = bus.read(parameter)
                    if not math.isclose(live, float(baseline[key]), rel_tol=1e-3, abs_tol=1e-6):
                        raise RuntimeError(f'Live {name}={live} differs from baseline; run read-gains/restore-gains')
                gains_modified = True  # output is still disabled here
                for name, value in gain_overrides.items():
                    parameter = GAIN_REGISTERS[name][0]
                    bus.write(parameter, value)
                    if not math.isclose(bus.read(parameter), value, rel_tol=1e-4, abs_tol=1e-6):
                        raise RuntimeError(f'Gain readback mismatch: {name}')
                bus.event(gain_override=gain_overrides, gain_baseline={
                    name: float(baseline[GAIN_REGISTERS[name][1]]) for name in gain_overrides})
            # Preload current position to avoid a jump to an old target on enable.
            bus.write(0x7016, initial_position)
            if abs(bus.read(0x7019)-initial_position) > .01:
                raise RuntimeError('Position changed during configuration')
            bus.exchange(3)
            enabled = True
            epoch = time.perf_counter()
            position_history = []
            stall_history = []
            guard = math.radians(args.travel_deg)*args.ratio
            velocity_scale = {'rs-00': 50, 'rs-01': 44, 'rs-02': 44, 'rs-03': 50,
                              'rs-04': 15, 'rs-05': 33, 'rs-06': 20}[args.model]
            previous_segment = None
            feedback = bytes(8)
            feedback_can_id = None
            for target_time, label, q, v, acceleration in rows:
                if stop_file.exists():
                    raise RuntimeError('External stop requested')
                delay = epoch+target_time-time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                if time.perf_counter()-(epoch+target_time) > .1:
                    raise RuntimeError('Control loop delayed >100ms')
                command = q0+args.direction*args.ratio*q
                fresh = False
                command_time = time.perf_counter()
                if profile=='csp':
                    feedback = bus.write(0x7016, command)
                    fresh = True
                elif label.startswith('leg_') and label != previous_segment:
                    endpoint = {'leg_1':args.amplitude_deg,'leg_2':0.,
                                'leg_3':-args.amplitude_deg,'leg_4':0.}[label]
                    feedback = bus.write(0x7016,q0+args.direction*args.ratio*math.radians(endpoint))
                    fresh = True
                if fresh:
                    feedback_can_id = getattr(bus, 'last_can_id', None)
                    if feedback_can_id is not None and (feedback_can_id >> 22) & 3 != 2:
                        raise RuntimeError('Motor left run mode during sequence')
                previous_segment = label
                actual = bus.read(0x7019)  # unwrapped float, not MIT angle scaling
                # 0x701B is noisy and unused for safety; lean telemetry skips it.
                speed = bus.read(0x701B) if telemetry == 'full' else None
                current = bus.read(0x701A)
                sample_time = time.perf_counter()
                position_history.append((sample_time, actual))
                while len(position_history) > 2 and position_history[1][0] <= sample_time-.1:
                    position_history.pop(0)
                elapsed = sample_time-position_history[0][0]
                position_speed = ((actual-position_history[0][1])/elapsed if elapsed >= .08 else None)
                if abs(actual-q0) > guard:
                    raise RuntimeError('Measured angle exceeds guard')
                if position_speed is not None and abs(position_speed) > min(velocity_scale, motor_speed_limit*args.ratio*2+.1):
                    raise RuntimeError('Position-derived speed exceeds guard')
                if abs(current) > args.current_limit*1.2+.1:
                    raise RuntimeError('Measured current exceeds guard')
                bus.event(segment=label, command_rad=command, actual_rad=actual,
                          velocity_radps=speed, current_a=current,
                          position_velocity_est_radps=position_speed,
                          swing_command_rad=q, swing_velocity_cmd_radps=v,
                          swing_acceleration_cmd_radps2=acceleration,
                          feedback_hex=feedback.hex(), origin_rad=q0,
                          target_time_s=target_time,
                          command_perf_ns=round(command_time*1e9),
                          fb_fresh=fresh,
                          **(decode_feedback(feedback, args.model, feedback_can_id) or {}))
                # A lagging but moving axis can still supply valid measured-angle
                # data. Abort actual high-current stalling, not tracking error alone.
                stall_history.append((sample_time, actual, abs(current)))
                while len(stall_history)>2 and stall_history[1][0] <= sample_time-.5:
                    stall_history.pop(0)
                if sample_time-stall_history[0][0] >= .45:
                    motion = max(x[1] for x in stall_history)-min(x[1] for x in stall_history)
                    mean_current = sum(x[2] for x in stall_history)/len(stall_history)
                    if (mean_current >= .9*args.current_limit and
                            motion < math.radians(.2)*args.ratio and
                            abs(actual-command) > math.radians(.25)*args.ratio):
                        raise RuntimeError('Current limit with stalled motion for 0.5s')
            bus.event(result='sequence_complete')
        except BaseException as exc:
            bus.event(result='aborted', reason=str(exc))
            raise
        finally:
            # For gain experiments keep one request/reply outstanding at a time.
            # Unacknowledged STOP bursts can disturb this AT adapter's next reply.
            if not gains_modified:
                for _ in range(3):
                    try:
                        bus.send(4)
                        time.sleep(.01)
                    except Exception:
                        pass
            if gains_modified:
                # Gains are written back only after a DISABLE reply confirms
                # mode 0 (reset). Without that ACK nothing more is sent.
                disable_state = confirm_disabled(bus)
                bus.event(disable_confirm=disable_state)
                report = (restore_gains(bus, baseline, gain_overrides)
                          if disable_state['confirmed'] else
                          {name: {'ok': False, 'error': 'DISABLE not confirmed; not written'}
                           for name in gain_overrides})
                gains_restored = all(x['ok'] for x in report.values())
                bus.event(gain_restore=report, gains_restored=gains_restored)
                if not gains_restored:
                    details = {'disable_confirm': disable_state, 'restore': report,
                               'gain_override': gain_overrides, 'run': str(args.output)}
                    (args.output/'GAIN_RESTORE_FAILED.json').write_text(
                        json.dumps(details, indent=2)+'\n')
                    restore_marker(args.output).write_text(json.dumps(details, indent=2)+'\n')
                    print('GAIN RESTORE FAILED: keep output OFF. Run restore-gains (or '
                          'power-cycle; gains were never saved to Flash). New runs in '
                          f'{args.output.parent} are blocked until restore-gains succeeds.',
                          file=sys.stderr)
            bus.port.close()
            bus.event(result='closed', was_enabled=enabled)
    if not gains_restored:
        raise RuntimeError('Gain restore failed; see GAIN_RESTORE_FAILED.json')


def read_gains(args):
    """Read-only: no enable/disable/write. Output matches motor-gains-readonly.json keys."""
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output/'transport.jsonl').open('w') as log:
        bus = MotorLink(args, log)
        try:
            values = {key: bus.read(parameter) for key, parameter in READ_GAINS}
        finally:
            bus.port.close()
    (args.output/'gains.json').write_text(json.dumps(values, indent=2)+'\n')
    print(json.dumps(values, indent=2))
    return values


def restore_gains_command(args):
    """Disable output, write baseline RAM gains, verify. Never saves to Flash."""
    if not args.execute:
        raise ValueError('--execute required')
    baseline = json.loads(args.gain_baseline.read_text())
    for name, (_, key) in GAIN_REGISTERS.items():
        if not (math.isfinite(float(baseline[key])) and float(baseline[key]) > 0):
            raise ValueError(f'Invalid baseline {key}')
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output/'transport.jsonl').open('w') as log:
        bus = MotorLink(args, log)
        try:
            disable_state = confirm_disabled(bus)
            if not disable_state['confirmed']:
                raise RuntimeError(f'DISABLE not confirmed, gains not written: {disable_state}')
            report = restore_gains(bus, baseline, GAIN_REGISTERS)
            final = {key: bus.read(parameter) for key, parameter in READ_GAINS}
        finally:
            bus.port.close()
    summary = {'disable_confirm': disable_state, 'restore': report, 'gains_after': final,
               'ok': all(x['ok'] for x in report.values())}
    marker = restore_marker(args.output)
    if summary['ok'] and marker.exists():
        summary['cleared_marker'] = json.loads(marker.read_text())
        marker.unlink()
    (args.output/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary, indent=2))
    if not summary['ok']:
        raise SystemExit('Gain restore failed: keep output OFF and power-cycle the motor')
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='action', required=True)
    p = sub.add_parser('probe', help='Read parameters only, never enable')
    p.add_argument('--port', required=True)
    p.add_argument('--baud', type=int, default=921600)
    p.add_argument('--ids', type=int, nargs='+', default=list(range(1, 17)))
    p.add_argument('--output', type=Path, required=True)
    p = sub.add_parser('run', help='ONE live swing, explicit commissioning settings required')
    p.add_argument('--port', required=True)
    p.add_argument('--baud', type=int, default=921600)
    p.add_argument('--motor-id', type=int, required=True)
    p.add_argument('--model', choices=[f'rs-0{i}' for i in range(7)], required=True)
    p.add_argument('--ratio', type=float, required=True, help='motor REPORTED output angle / swing angle; not internal gearbox ratio')
    p.add_argument('--direction', type=int, choices=[-1, 1], required=True)
    p.add_argument('--current-limit', type=float, required=True, help='motor phase current A')
    p.add_argument('--travel-deg', type=float, required=True, help='permitted swing amplitude from current angle')
    p.add_argument('--amplitude-deg', type=float, default=5)
    p.add_argument('--vmax', type=float, default=.1)
    p.add_argument('--motor-speed-limit', type=float,
                   help='Actuator speed ceiling; may exceed trajectory vmax for catch-up')
    p.add_argument('--amax', type=float, default=.1)
    p.add_argument('--capture-hz', type=int, choices=[25, 50], default=50,
                   help='Planned MCU recording rate; does not start the MCU logger')
    p.add_argument('--origin-json', type=Path,
                   help='Saved fixture zero: motor_id, model, position_rad; no encoder zero write')
    p.add_argument('--return-speed', type=float, default=.005)
    p.add_argument('--return-only', action='store_true',
                   help='Explicitly re-arm and return to saved zero; no swing or new zero')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--clearance-scan',action='store_true',help='User-authorized slow +/-60deg clearance check; motor/CAN logs only, not a single MCU RAM capture')
    p.add_argument('--profile', choices=['csp','pp'], default='csp')
    p.add_argument('--control-hz', type=int, choices=[50, 100], default=50,
                   help='Reference/telemetry loop rate (default 50 = previous behaviour)')
    p.add_argument('--telemetry', choices=['full', 'lean'], default='full',
                   help='lean skips noisy 0x701B read; velocity comes from type-2 feedback')
    p.add_argument('--temp-gain', action='append', metavar='NAME=VALUE',
                   help=f'RAM-only gain for this run, restored after DISABLE; NAME in {sorted(GAIN_REGISTERS)}')
    p.add_argument('--gain-baseline', type=Path,
                   help='Read-only gain JSON (e.g. config/motor-gains-readonly.json)')
    p.add_argument('--output', type=Path, required=True)
    for name, text in [('read-gains', 'Read-only gain/PP parameter readback, never enables'),
                       ('restore-gains', 'DISABLE then write baseline RAM gains and verify')]:
        p = sub.add_parser(name, help=text)
        p.add_argument('--port', required=True)
        p.add_argument('--baud', type=int, default=921600)
        p.add_argument('--motor-id', type=int, required=True)
        p.add_argument('--output', type=Path, required=True)
        if name == 'restore-gains':
            p.add_argument('--gain-baseline', type=Path, required=True)
            p.add_argument('--execute', action='store_true')
    p = sub.add_parser('plan', help='Generate CSV, no hardware access')
    p.add_argument('--amplitude-deg', type=float, default=5)
    p.add_argument('--vmax', type=float, default=.1, help='swing output rad/s')
    p.add_argument('--amax', type=float, default=.1, help='swing output rad/s^2')
    p.add_argument('--hz', type=int, default=50)
    p.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    if a.action == 'probe':
        if not all(1 <= device <= 255 for device in a.ids):
            ap.error('Motor IDs must be 1..255')
        probe(a)
    elif a.action == 'run':
        run(a)
    elif a.action == 'read-gains':
        read_gains(a)
    elif a.action == 'restore-gains':
        restore_gains_command(a)
    else:
        rows = trajectory(math.radians(a.amplitude_deg), a.vmax, a.amax, a.hz)
        a.output.parent.mkdir(parents=True, exist_ok=True)
        with a.output.open('x', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['time_s', 'segment', 'swing_position_rad', 'velocity_radps', 'acceleration_radps2'])
            writer.writerows(rows)
        print(json.dumps({'duration_s': len(rows)/a.hz, 'samples': len(rows),
                          'max_velocity_radps': max(abs(r[3]) for r in rows),
                          'max_acceleration_radps2': max(abs(r[4]) for r in rows)}))


if __name__ == '__main__':
    main()
