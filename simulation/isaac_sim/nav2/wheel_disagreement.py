"""Causal longitudinal wheel/gyro consistency check on simulator sensor ticks."""
import argparse
import json
from pathlib import Path

import numpy as np

from calibrate_wheel_balance import fit


def disagreement_history(log, balance, hz):
    ticks = np.array(log['sensor_ticks'])
    if log['dt'] != .001 or 1000 % hz:
        raise ValueError("Expected integer tick and sample windows")
    step = 1000//hz
    count = len(ticks)//step
    right, left = ticks[:count*step,1:3].reshape(count,step,2).sum(axis=1).T
    wheel_angle = (-right*(1+balance)-left*(1-balance))*(58*np.pi/(8192*160))
    rates = np.r_[log['initial_rate_rad_s'],ticks[step-1:count*step:step,3]]
    gyro_angle = .5*(rates[:-1]+rates[1:])/hz
    cumulative = np.r_[0.,np.cumsum(wheel_angle-gyro_angle)]
    return cumulative


def monitor(log, balance, hz, window_ms):
    step = 1000//hz
    if window_ms < step or window_ms % step:
        raise ValueError("Window must span a whole number of gyro samples")
    cumulative = disagreement_history(log, balance, hz)
    count = len(cumulative)-1
    length = window_ms//step
    residual = (cumulative[length:]-cumulative[:-length])/(window_ms*.001)
    return np.arange(length,count+1)/hz, residual


def correction_events(log, hz, speed_scaled=False):
    # Input counts are already balance-calibrated. On entry, repair the
    # disagreement accumulated before detection; exclude previously used samples.
    history = disagreement_history(log, 0., hz)
    step = 1000//hz
    length = 80//step
    thresholds = np.full(max(0, len(history)-length), .075)
    if speed_scaled:
        # Differential yaw error from a fixed wheel-scale error grows with distance.
        counts = np.asarray(log['sensor_ticks'])[:, 1:3]
        forward_mm = (counts[:, 1]-counts[:, 0])*(58*np.pi/(2*8192))
        travel = np.r_[0., np.cumsum(abs(forward_mm))][::step]
        speed_mps = (travel[length:]-travel[:-length])/80.
        thresholds = np.clip(.075*speed_mps/4., .025, .075)
    last_corrected = 0
    events = {}
    for i in range(length, len(history)):
        if abs(history[i]-history[i-length]) > thresholds[i-length]*.080:
            start = max(last_corrected, i-length)
            events[i*step] = history[i]-history[start]
            last_corrected = i
    return events


def blend_gyro(log, hz, yaw_events, weight):
    """Share nominal yaw increments; retain full disagreement repair on flagged intervals."""
    history = disagreement_history(log, 0., hz)
    stride = 1000//hz
    corrections = {i*stride: float(weight*delta) for i, delta in enumerate(np.diff(history), 1)}
    # The nominal fraction of every past interval has already been corrected.
    for tick, delta in yaw_events.items():
        corrections[tick] += (1-weight)*delta
    return corrections


def longitudinal_repairs(log, hz, yaw_events):
    """Select a wheel only if one gyro-compensated speed continues the pre-event trend."""
    step = 1000//hz
    counts = np.asarray(log['sensor_ticks'])
    n = len(counts)//step
    if not n:
        return {}
    mm_per_count = 58*np.pi/8192
    speed = counts[:n*step, 1:3].reshape(n, step, 2).sum(axis=1)*[-1., 1.]*mm_per_count*hz
    gyro = np.r_[log['initial_rate_rad_s'], counts[step-1:n*step:step, 3]]
    speed -= (.5*(gyro[1:]+gyro[:-1]))[:, None]*np.array([80., -80.])
    previous = -step
    wheel = None
    carry = 0.
    repairs = {}
    for tick, yaw_error in yaw_events.items():
        if tick-previous != step:
            end = tick//step
            # Fit the common forward speed before the 80 ms detection window.
            baseline = speed[max(0, end-200//step):end-80//step].mean(axis=1)
            wheel = None
            carry = 0.
            if len(baseline) >= 4:
                t = np.arange(len(baseline))
                slope, offset = np.polyfit(t, baseline, 1)
                predicted = offset+slope*(len(t)-1+80//step)
                noise = np.sqrt(np.mean((baseline-offset-slope*t)**2))
                error = abs(speed[end-1]-predicted)
                suspect = int(np.argmax(error))
                separation = abs(speed[end-1, 0]-speed[end-1, 1])
                trend_change = abs(slope)*(80//step)
                if trend_change < .5*separation and error[1-suspect]+3*noise < .35*separation:
                    wheel = suspect+1
        if wheel is not None:
            change = yaw_error*160/mm_per_count+carry
            delta = round(change)
            carry = change-delta
            repairs[tick] = (wheel, delta)
        previous = tick
    return repairs


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('calibration',type=Path)
    parser.add_argument('input',type=Path)
    parser.add_argument('--hz', type=int, choices=[50,100,200], default=50)
    parser.add_argument('--window-ms',type=int,default=80)
    parser.add_argument('--threshold-rad-s',type=float,default=.075)
    args=parser.parse_args()
    if args.threshold_rad_s <= 0 or args.window_ms <= 0:
        parser.error("Window and threshold must be positive")
    balance=fit(json.loads(args.calibration.read_text())['straight'])
    t,r=monitor(json.loads(args.input.read_text())['straight'],balance,args.hz,args.window_ms)
    print(json.dumps(dict(balance=balance, t=t.tolist(), residual_rad_s=r.tolist(),
                          inconsistent=(abs(r)>args.threshold_rad_s).tolist())))
