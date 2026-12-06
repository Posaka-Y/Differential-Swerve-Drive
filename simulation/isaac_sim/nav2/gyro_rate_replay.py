"""Replay identical simulated encoder increments through the native F405 fusion core."""
import argparse
import csv
import ctypes
import json
import math
from pathlib import Path


def add_static_gyro_trace(log, path, start_s):
    """Overlay a stationary F405 swing-logger recording (2000 deg/s full scale)."""
    import numpy as np

    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows or any(int(row['flags']) & 1 == 0 for row in rows):
        raise ValueError('Missing or invalid stationary IMU data')
    times = np.array([int(row['imu_us']) for row in rows], dtype=float)*1e-6
    times -= times[0]
    if np.any(np.diff(times) <= 0) or not math.isfinite(start_s) or start_s < 5.:
        raise ValueError('Expected increasing IMU times and a window after 5 s of calibration')
    if any(len({row[key] for row in rows}) != 1 for key in ('count_J4','count_J5','count_J6')):
        raise ValueError('Static reference includes wheel movement')
    reference = -np.deg2rad(np.array([int(row['gz_raw']) for row in rows])*2000/32768)
    reference -= reference[times < 5.].mean()
    requested = start_s + log['dt']*np.arange(len(log['sensor_ticks'])+1)
    if requested[-1] > times[-1]:
        raise ValueError('Static window ends outside the recording')
    noise = np.interp(requested, times, reference)
    log['initial_rate_rad_s'] += noise[0]
    for tick, value in zip(log['sensor_ticks'], noise[1:], strict=True):
        tick[3] += value
    log['static_gyro_window_s'] = start_s


def replay(log, api, rate_hz, bridge=False, corrections=None, repairs=None):
    if log['dt'] != .001 or len(log['sensor_ticks'])+1 != len(log['truth']):
        raise ValueError("Expected a 1 ms ground-motion capture")
    handle = api.dsd_f405_create()
    if not handle:
        raise MemoryError("F405 allocation failed")
    pose = (ctypes.c_float*3)()
    counts = ctypes.c_int32*3
    stride = 1000//rate_hz if rate_hz else None
    output = []
    interval_wheel_yaw = 0.
    previous_gyro = log['initial_rate_rad_s']
    try:
        for tick, (a, b, c, gyro) in enumerate([[0, 0, 0, log['initial_rate_rad_s']], *log['sensor_ticks']]):
            if corrections is not None:
                angle = (-b-c)*58*math.pi/(8192*160) - corrections.get(tick, 0.)
                delta = counts(a,b,c)
                if repairs and tick in repairs:
                    wheel, change = repairs[tick]
                    delta[wheel] += change
                fault = api.dsd_trial_increment_pose(handle, delta, angle, pose)
            elif bridge:
                # Wheel yaw predicts between gyro samples. At a new sample only
                # now is the trapezoidal gyro integral for the past interval known.
                angle = (-b-c)*58*math.pi/(8192*160)
                interval_wheel_yaw += angle
                if tick and tick % stride == 0:
                    angle += .5*(previous_gyro+gyro)*stride*.001 - interval_wheel_yaw
                    interval_wheel_yaw = 0.
                    previous_gyro = gyro
                fault = api.dsd_trial_increment_pose(handle, counts(a,b,c), angle, pose)
            elif stride:
                fault = api.dsd_trial_pose(handle, tick*1000, counts(a,b,c), tick % stride == 0,
                                           gyro, tick == 0, pose)
            else:
                fault = api.dsd_trial_wheel_pose(handle, counts(a,b,c), pose)
            if fault:
                raise RuntimeError(f"F405 fault {fault} at {tick} ms")
            output.append([pose[0]/1000, pose[1]/1000, pose[2]])
    finally:
        api.dsd_f405_destroy(handle)
    if rate_hz == 50 and not bridge and corrections is None and 'f405' in log and 'encoder_perturbation' not in log and 'static_gyro_window_s' not in log and output != log['f405']:
        raise ValueError("50 Hz control replay diverged from native recorded poses")
    return dict(log, f405=output, gyro_sample_hz=rate_hz, wheel_between_gyro=bridge, disagreement_correction=corrections is not None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--library', required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--rate-hz', type=int, choices=[50,100,200,500,1000])
    source.add_argument('--wheel-yaw', action='store_true', help="Use the native three-wheel estimator as a comparison")
    parser.add_argument('--wheel-between-gyro', action='store_true')
    parser.add_argument('--guard-wheel-yaw', action='store_true',
                        help="Test wheel yaw with causal gyro correction at detected disagreements")
    parser.add_argument('--speed-scaled-guard', action='store_true',
                        help='Scale the wheel/gyro disagreement threshold with observed travel speed')
    parser.add_argument('--repair-longitudinal', action='store_true',
                        help='Test forward-distance correction on an identified slipping wheel')
    parser.add_argument('--nominal-gyro-weight', type=float, default=0.,
                        help='Trial gyro fraction between wheel disagreement events (0..1)')
    parser.add_argument('--static-gyro-csv', type=Path, help='Overlay residual Z gyro from a stationary 2000 deg/s swing capture')
    parser.add_argument('--gyro-gain', type=float, default=1., help='Scale the entire replay gyro measurement, including any static trace')
    parser.add_argument('--static-window-s', type=float, default=5., help='Window start after initial 5 s calibration')
    args = parser.parse_args()
    if not 0 <= args.nominal_gyro_weight <= 1 or (args.nominal_gyro_weight and not args.guard_wheel_yaw):
        parser.error('Nominal gyro blending requires --guard-wheel-yaw and a weight in [0,1]')
    if args.repair_longitudinal and not args.guard_wheel_yaw:
        parser.error('--repair-longitudinal requires --guard-wheel-yaw')
    if args.speed_scaled_guard and not args.guard_wheel_yaw:
        parser.error('--speed-scaled-guard requires --guard-wheel-yaw')
    if args.guard_wheel_yaw and (not args.rate_hz or args.wheel_between_gyro):
        parser.error('--guard-wheel-yaw requires a gyro rate and a separate comparison run')
    if args.wheel_between_gyro and not args.rate_hz:
        parser.error('--wheel-between-gyro requires --rate-hz')
    api = ctypes.CDLL(str(args.library.resolve()))
    api.dsd_f405_create.restype = ctypes.c_void_p
    api.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
    api.dsd_trial_pose.argtypes = [ctypes.c_void_p,ctypes.c_uint64,ctypes.POINTER(ctypes.c_int32),
                                   ctypes.c_uint,ctypes.c_float,ctypes.c_uint,ctypes.POINTER(ctypes.c_float)]
    if args.wheel_between_gyro or args.guard_wheel_yaw:
        api.dsd_trial_increment_pose.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_int32),
                                                  ctypes.c_float,ctypes.POINTER(ctypes.c_float)]
    if args.wheel_yaw:
        api.dsd_trial_wheel_pose.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_int32),ctypes.POINTER(ctypes.c_float)]
    log = json.loads(args.input.read_text())
    if args.static_gyro_csv:
        add_static_gyro_trace(log['straight'], args.static_gyro_csv, args.static_window_s)
    if not math.isfinite(args.gyro_gain) or args.gyro_gain <= 0:
        parser.error('Expected a positive finite gyro gain')
    if args.gyro_gain != 1.:
        if args.wheel_yaw:
            parser.error('Gyro gain requires gyro-based replay')
        motion = log['straight']
        motion['initial_rate_rad_s'] *= args.gyro_gain
        for sample in motion['sensor_ticks']:
            sample[3] *= args.gyro_gain
        motion['gyro_gain'] = args.gyro_gain
        motion.pop('f405', None)
    corrections = None
    if args.guard_wheel_yaw:
        from wheel_disagreement import correction_events
        corrections = correction_events(log['straight'], args.rate_hz, args.speed_scaled_guard)
    repairs = None
    if args.repair_longitudinal:
        from wheel_disagreement import longitudinal_repairs
        repairs = longitudinal_repairs(log['straight'], args.rate_hz, corrections)
        log['straight']['wheel_repairs'] = repairs
    if args.nominal_gyro_weight:
        from wheel_disagreement import blend_gyro
        corrections = blend_gyro(log['straight'], args.rate_hz, corrections, args.nominal_gyro_weight)
        log['straight']['nominal_gyro_weight'] = args.nominal_gyro_weight
    log['straight'] = replay(log['straight'], api, args.rate_hz, args.wheel_between_gyro, corrections, repairs)
    if args.speed_scaled_guard:
        log['straight']['speed_scaled_guard'] = True
    args.output.write_text(json.dumps(log, allow_nan=False))
