"""PC position P + velocity FF -> RS02 velocity PI -> internal current/FOC.

Uses the manufacturer's private CAN parameter API through the already tested
official-USB AT transport. No GUI, motor Flash write or zero change.
Optional velocity KP changes are RAM-only and restored after acknowledged stop.
"""
import argparse
import json
import math
import struct
import time
from pathlib import Path
from robstride_swing import MotorLink, confirm_disabled, trajectory, restore_gains
from swing_profiles import smooth_trajectory, continuous_trajectory, leg_spec

WATCHDOG = 4000  # 20,000 ticks = 1 second, official RS02 manual 0x7028


def read_u32(bus, parameter):
    data = bus.exchange(17, struct.pack('<HHI', parameter, 0, 0), parameter)
    return struct.unpack_from('<I', data, 4)[0]


def velocity_target(position_ref, velocity_ff, actual, kp, speed_limit,
                    previous, accel_limit, dt):
    """All quantities at reported OUTPUT shaft: rad, rad/s, rad/s²; kp [1/s]."""
    if not all(math.isfinite(x) for x in (position_ref, velocity_ff, actual, kp,
                                         speed_limit, previous, accel_limit, dt)):
        raise ValueError('Non-finite control input')
    if kp <= 0 or speed_limit <= 0 or accel_limit <= 0 or not 0 < dt <= .1:
        raise ValueError('Invalid controller settings or timestep')
    raw = velocity_ff+kp*(position_ref-actual)
    bounded = max(-speed_limit, min(speed_limit, raw))
    command = max(previous-accel_limit*dt, min(previous+accel_limit*dt, bounded))
    return command, raw


def watchdog_check(bus, ticks=WATCHDOG):
    """Zero-speed enable, silence 350ms, query with zero-speed write, require OFF.

    The final write cannot enable an OFF motor. If watchdog were ineffective,
    its status would still report RUN. This checks expiry by 350ms, not an exact
    200ms stop latency. No nonzero velocity is sent in this test.
    """
    bus.write(0x700A, 0.)
    bus.exchange(3)
    if (bus.last_can_id >> 22) & 3 != 2:
        raise RuntimeError('Zero-speed enable did not report RUN')
    start = time.perf_counter_ns()
    time.sleep(.35)
    bus.write(0x700A, 0.)
    mode = (bus.last_can_id >> 22) & 3
    result = {'watchdog_ticks': ticks, 'configured_s': ticks/20000.,
              'query_elapsed_s': (time.perf_counter_ns()-start)/1e9,
              'mode_after_silence': mode, 'passed': mode == 0}
    bus.event(watchdog_test=result)
    if not result['passed']:
        raise RuntimeError('Motor watchdog did not stop zero-speed run; refusing motion')
    return result


def stage_limits(stage, extended=False):
    """Explicit staged tests, not a motor/mechanical capability declaration."""
    if stage == '0.5':
        return (25,28,.65,1.2,2.4), .5, 2000, 2., .10
    if stage == '1.0':
        return (25,28,1.2,4.,6.), 1., 1000, 3., .08
    if stage == 'wide45-1.25':
        return (45,48,1.4,4.,6.), 1.25, 1000, 3., .08
    if stage is not None:
        raise ValueError('Unknown speed stage')
    return ((25,28,.4,.8,1.5) if extended else (5,7,.15,.2,.5)), None, WATCHDOG, None, None


def run(a):
    control_amax = a.amax if a.control_amax is None else a.control_amax
    if not all(math.isfinite(x) for x in (a.current_limit,a.amplitude_deg,a.travel_deg,
                                         a.vmax,a.speed_limit,a.amax,a.kp,control_amax)):
        raise ValueError('Non-finite cascade configuration')
    if (not a.execute and not a.dry_run) or a.current_limit <= 0 or a.current_limit > 3:
        raise ValueError('Explicit --execute and current limit 0..3 A required')
    if a.velocity_kp not in (5., 7.5):
        raise ValueError('Velocity KP must be baseline 5 or tested candidate 7.5')
    stage = getattr(a,'speed_stage',None)
    extended = a.extended_envelope or stage is not None
    limits,reference_cap,watchdog_ticks,tracking_limit,tracking_duration=stage_limits(stage,a.extended_envelope)
    if getattr(a,'actual_motion_reference',False):
        tracking_limit=None
    angle_cap,travel_cap,speed_cap,accel_cap,correction_cap = limits
    if reference_cap is not None and a.vmax>reference_cap:
        raise ValueError('Requested speed exceeds selected stage')
    if not 0 < a.amplitude_deg <= angle_cap or not a.amplitude_deg < a.travel_deg <= travel_cap:
        raise ValueError('Cascade amplitude/travel envelope exceeded')
    if not 0 < a.vmax <= a.speed_limit <= speed_cap or not 0 < a.amax <= accel_cap or not 0 < a.kp <= 30:
        raise ValueError('Initial cascade speed/acceleration/gain bound exceeded')
    if not a.amax <= control_amax <= correction_cap:
        raise ValueError('Correction acceleration outside envelope')
    stop_file = a.output.parent/'STOP_REQUESTED'
    if stop_file.exists() or (a.output.parent/'GAIN_RESTORE_REQUIRED.json').exists():
        raise RuntimeError('A previous stop/restore remains latched')
    origin = json.loads(a.origin_json.read_text())
    if origin['motor_id'] != a.motor_id or origin['model'] != 'rs-02':
        raise ValueError('Origin does not match RS02 motor')
    q0 = float(origin['position_rad'])
    if not math.isfinite(q0) or not 1 <= a.motor_id <= 255:
        raise ValueError('Invalid saved zero or motor ID')
    generator = {'smooth-trapezoid':smooth_trajectory,'continuous-sweep':continuous_trajectory,'quintic':trajectory}[a.profile]
    rows = generator(math.radians(a.amplitude_deg), a.vmax, a.amax, 50)
    if not 0<a.capture_seconds<=1700/a.capture_hz or a.capture_hz not in (25,50):
        raise ValueError('Invalid MCU capture duration/rate')
    if len(rows)/50 > a.capture_seconds-3:
        raise ValueError('Trial must fit MCU capture with 3s setup margin')
    metadata={'reference_duration_s':len(rows)/50,'capture_hz':a.capture_hz,
              'capture_seconds':a.capture_seconds,'hardware_verified':False,
              'speed_stage':stage,'watchdog_ticks':watchdog_ticks,
              'online_tracking_limit_deg':tracking_limit,
              'evaluation_reference':'measured motor angle' if getattr(a,'actual_motion_reference',False) else 'command tracking commissioning',
              'note':'Reference feasibility only; motor/MCU recording must be checked independently'}
    if a.profile in ('smooth-trapezoid','continuous-sweep'):
        metadata['leg']=leg_spec(math.radians(a.amplitude_deg)*(2 if a.profile=='continuous-sweep' else 1),a.vmax,a.amax)
    if a.dry_run:
        print(json.dumps(metadata,indent=2));return
    a.output.mkdir(parents=True, exist_ok=False)
    (a.output/'settings.json').write_text(json.dumps(vars(a), default=str, indent=2)+'\n')
    (a.output/'trajectory.json').write_text(json.dumps(metadata,indent=2)+'\n')
    with (a.output/'motor.jsonl').open('w') as log:
        bus = MotorLink(a, log)
        gains_modified = False
        restore_ok = True
        try:
            stopped = confirm_disabled(bus)
            if not stopped['confirmed']:
                raise RuntimeError('Initial DISABLE not confirmed')
            positions = []
            for _ in range(4):
                positions.append(bus.read(0x7019)); time.sleep(.05)
            if max(positions)-min(positions) > .005 or abs(positions[-1]-q0) > .005:
                raise RuntimeError('Not stationary at saved fixture zero')
            if not math.isclose(bus.read(0x701F), 5., abs_tol=1e-5):
                raise RuntimeError('Velocity KP does not match baseline 5')
            if a.velocity_kp != 5.:
                gains_modified = True
                bus.write(0x701F, a.velocity_kp)
                if not math.isclose(bus.read(0x701F), a.velocity_kp, abs_tol=1e-5):
                    raise RuntimeError('Velocity KP readback mismatch')
            bus.write(0x7005, 2, integer=True)
            bus.write(0x7018, a.current_limit)
            bus.write(0x7022, control_amax)
            bus.write(0x700A, 0.)
            bus.write(0x7028, watchdog_ticks, integer=True)
            if bus.read(0x7005, True) != 2 or read_u32(bus, 0x7028) != watchdog_ticks:
                raise RuntimeError('Velocity mode/watchdog readback mismatch')
            for parameter, expected in [(0x7018,a.current_limit),(0x7022,control_amax)]:
                if not math.isclose(bus.read(parameter),expected,rel_tol=1e-4,abs_tol=1e-5):
                    raise RuntimeError('Velocity/current/acceleration readback mismatch')
            (a.output/'watchdog.json').write_text(json.dumps(watchdog_check(bus,watchdog_ticks),indent=2)+'\n')
            bus.write(0x700A, 0.)
            bus.exchange(3)
            epoch = time.perf_counter()
            previous_time = epoch-.02
            previous_command = 0.
            history = []
            tracking_since = None
            for target_time, segment, q, ff, acc in rows:
                if stop_file.exists():
                    raise RuntimeError('External stop requested')
                delay = epoch+target_time-time.perf_counter()
                if delay > 0: time.sleep(delay)
                now = time.perf_counter()
                dt = now-previous_time
                timing_limit = min(.1,.8*watchdog_ticks/20000.)
                if now-epoch-target_time > timing_limit or dt > timing_limit:
                    raise RuntimeError('Outer-loop timing lost; stopping')
                actual = bus.read(0x7019)
                if tracking_limit is not None and abs(q0+q-actual)>math.radians(tracking_limit):
                    if tracking_since is None:tracking_since=now
                    if now-tracking_since>=tracking_duration:
                        raise RuntimeError('Fast-stage tracking limit exceeded')
                else:tracking_since=None
                command, raw = velocity_target(q0+q,ff,actual,a.kp,a.speed_limit,
                                                previous_command,control_amax,dt)
                bus.write(0x700A, command)
                if (bus.last_can_id >> 22)&3 != 2:
                    raise RuntimeError('Motor left RUN state')
                current = bus.read(0x701A)
                t = time.perf_counter()
                history.append((t,actual,abs(current)))
                while len(history)>2 and history[1][0] < t-.5: history.pop(0)
                if abs(actual-q0) > math.radians(a.travel_deg):
                    raise RuntimeError('Angle envelope exceeded')
                if abs(current) > a.current_limit*1.2+.1:
                    raise RuntimeError('Overcurrent guard')
                if t-history[0][0]>.1:
                    measured_speed=(actual-history[0][1])/(t-history[0][0])
                    speed_guard=max(.3,1.5*a.speed_limit) if extended else .3
                    if abs(measured_speed)>speed_guard: raise RuntimeError('Position-speed guard')
                if t-history[0][0]>=.45:
                    motion=max(x[1] for x in history)-min(x[1] for x in history)
                    mean_i=sum(x[2] for x in history)/len(history)
                    if mean_i>=.9*a.current_limit and motion<math.radians(.2) and abs(q0+q-actual)>math.radians(.25):
                        raise RuntimeError('High-current stall')
                bus.event(segment=segment,command_rad=q0+q,actual_rad=actual,origin_rad=q0,
                          swing_command_rad=q,swing_velocity_cmd_radps=ff,
                          swing_acceleration_cmd_radps2=acc,velocity_ref_radps=command,
                          velocity_unclamped_radps=raw,position_error_rad=q0+q-actual,
                          current_a=current,target_time_s=target_time,outer_kp_per_s=a.kp)
                previous_command=command;previous_time=now
            bus.event(result='sequence_complete')
        except BaseException as exc:
            bus.event(result='aborted',reason=str(exc));raise
        finally:
            try: bus.write(0x700A,0.)
            except Exception as exc: bus.event(zero_velocity_error=str(exc))
            stopped=confirm_disabled(bus)
            bus.event(disable_confirm=stopped)
            if not stopped['confirmed']:
                stop_file.write_text(f'Cascade stop unconfirmed; motor watchdog configured {watchdog_ticks/20000.:g}s\n')
            if gains_modified:
                report = (restore_gains(bus, {'velocity_kp': 5.}, ['spd_kp'])
                          if stopped['confirmed'] else {'spd_kp': {'ok': False}})
                bus.event(gain_restore=report)
                restore_ok = all(item['ok'] for item in report.values())
                if not restore_ok:
                    (a.output.parent/'GAIN_RESTORE_REQUIRED.json').write_text(
                        json.dumps({'run': str(a.output), 'report': report}, indent=2)+'\n')
            bus.port.close()
        if not stopped['confirmed'] or not restore_ok:
            raise RuntimeError('Stop or gain restore unconfirmed; batch blocked')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',default='COM13');p.add_argument('--baud',type=int,default=921600)
    p.add_argument('--motor-id',type=int,default=1);p.add_argument('--origin-json',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--execute',action='store_true')
    p.add_argument('--current-limit',type=float,default=2.)
    p.add_argument('--amplitude-deg',type=float,default=5.);p.add_argument('--travel-deg',type=float,default=7.)
    p.add_argument('--vmax',type=float,default=.05);p.add_argument('--speed-limit',type=float,default=.1)
    p.add_argument('--amax',type=float,default=.1);p.add_argument('--kp',type=float,default=3.)
    p.add_argument('--velocity-kp',type=float,default=5.,help='RAM-only inner KP; restored to 5 after confirmed stop')
    p.add_argument('--control-amax',type=float,help='Feedback correction/motor acceleration ceiling; reference still uses --amax')
    p.add_argument('--profile',choices=['quintic','smooth-trapezoid','continuous-sweep'],default='quintic')
    p.add_argument('--extended-envelope',action='store_true',help='Explicit commissioning envelope: <=25deg, <=0.4rad/s, reference acceleration<=0.8; not hardware qualification')
    p.add_argument('--speed-stage',choices=['0.5','1.0','wide45-1.25'],help='Explicit diagnostic envelope; wide45-1.25 requires user-authorized45deg range; actual angle/current/timing guards remain')
    p.add_argument('--actual-motion-reference',action='store_true',help='IMU/ODOM evaluation against measured motor motion; reference tracking is diagnostic, not a motion stop condition; actual angle/current/speed/timing/stall guards remain')
    p.add_argument('--capture-hz',type=int,default=50)
    p.add_argument('--capture-seconds',type=float,default=30.)
    p.add_argument('--dry-run',action='store_true',help='Validate reference without opening serial port or enabling motor')
    run(p.parse_args())


if __name__=='__main__':main()
