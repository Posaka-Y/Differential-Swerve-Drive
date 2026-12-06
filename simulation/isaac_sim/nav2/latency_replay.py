"""Compare receipt- and capture-time anchoring on an existing AMCL replay."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.localization.core import Pose


def compare(log, replay, scan_enabled, delay_ms, predict_one_tick=False, prepared_anchors=None):
    dt = log['dt']
    period = round(.010 / dt)
    if not np.isclose(period * dt, .010):
        raise ValueError('Expected a physics timestep dividing the 100 Hz odometry period')
    timestamps = np.array(replay['t'])[scan_enabled]
    capture = np.rint(timestamps / dt).astype(int)
    if np.any(capture % period):
        raise ValueError('Expected capture times aligned with the recorded 100 Hz F405 samples')
    # The first controller tick on or after delivery can consume this correction.
    receipt = capture + int(np.ceil(delay_ms / 10)) * period
    observed = np.asarray(replay['amcl'])[scan_enabled]
    odom = log['f405']
    anchors = (np.asarray(odom)[capture] if prepared_anchors is None
               else np.asarray(prepared_anchors)[scan_enabled])
    origin = Pose(*log['initial'])
    errors = {'receipt': [], 'capture': []}
    peaks = {}
    if predict_one_tick and (delay_ms < 10 or receipt[0] < 2*period):
        raise ValueError('One-tick prediction requires an available historical anchor and two odometry frames')
    next_scan = 0
    corrections = {}
    for tick in range(receipt[0], len(odom), period):
        if predict_one_tick:
            last = Pose(*odom[tick-period])
            previous = Pose(*odom[tick-2*period])
            current = last.compose(previous.inverse().compose(last))
        else:
            current = Pose(*odom[tick])
        if next_scan < len(receipt) and tick == receipt[next_scan]:
            pose = Pose(*observed[next_scan])
            corrections['capture'] = pose.compose(Pose(*anchors[next_scan]).inverse())
            corrections['receipt'] = pose.compose(current.inverse())
            next_scan += 1
        truth = origin.compose(Pose(*log['truth'][tick]))
        for key, transform in corrections.items():
            estimate = transform.compose(current)
            offset = truth.inverse().compose(estimate)
            error = 1000*np.hypot(offset.x, offset.y)
            errors[key].append(error)
            if key not in peaks or error > peaks[key]['peak_mm']:
                peaks[key] = dict(peak_mm=error, peak_time_s=tick*dt,
                                  peak_forward_mm=1000*offset.x, peak_left_mm=1000*offset.y)
    if not errors['capture']:
        raise ValueError('No corrections arrived within the log')
    return {key: dict(**peaks[key], rmse_mm=np.sqrt(np.mean(np.square(e))),
                      over_20mm_s=.01*np.count_nonzero(np.asarray(e[:-1]) > 20))
            for key, e in errors.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('prepared', type=Path)
    parser.add_argument('amcl', type=Path)
    parser.add_argument('--delay-ms', type=float, nargs='+', default=[0., 25., 50., 100.])
    parser.add_argument('--predict-one-tick', action='store_true',
                        help="Latest F405 frame is 10 ms old; extrapolate its last SE(2) increment")
    args = parser.parse_args()
    log = json.loads(args.log.read_text())
    replay = json.loads(args.amcl.read_text())
    with np.load(args.prepared) as data:
        if not np.array_equal(data['t'], replay['t']):
            parser.error('Prepared scan times do not match the AMCL replay')
        enabled = data['enabled']
        clock_ms = float(data.get('clock_ms', 0.))
        anchors = data['odom'] if clock_ms else None
    for delay in args.delay_ms:
        if not np.isfinite(delay) or delay < 0:
            parser.error('Delay must be finite and nonnegative')
        available_ms = np.ceil(delay/10)*10 - (10 if args.predict_one_tick else 0)
        if clock_ms and np.ceil(clock_ms/10)*10 > available_ms:
            parser.error('Shifted anchor needs odometry unavailable at correction receipt')
        print(json.dumps(dict(delay_ms=delay, clock_ms=clock_ms,
                              **compare(log, replay, enabled, delay, args.predict_one_tick, anchors))))
