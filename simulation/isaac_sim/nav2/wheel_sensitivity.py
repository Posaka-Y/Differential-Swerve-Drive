"""Apply a count-scale perturbation to simulated F405 encoder increments."""
import argparse
import json
import math
from pathlib import Path


def perturb(log, channel, pct, start, end):
    carry = 0.
    for tick, sample in enumerate(log['sensor_ticks'], 1):
        if start <= tick*log['dt'] < end:
            count = sample[channel]*(1+pct/100) + carry
            sample[channel] = round(count)
            carry = count-sample[channel]
    # Save the original trajectory as reference; regenerate the F405 pose before use.
    if 'f405' in log:
        log['original_f405'] = log.pop('f405')
    log['encoder_perturbation'] = dict(channel=channel, pct=pct, start_s=start, end_s=end)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--wheel', choices=['J4','J5','J6'], required=True)
    parser.add_argument('--pct', type=float, required=True)
    parser.add_argument('--start', type=float, default=0.)
    parser.add_argument('--end', type=float)
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    log = data['straight']
    end = args.end if args.end is not None else (1+len(log['sensor_ticks']))*log['dt']
    if not (0 <= args.start < end and math.isfinite(end) and math.isfinite(args.pct) and args.pct > -100):
        parser.error('Expected finite positive scale and a nonempty time interval')
    perturb(log,['J4','J5','J6'].index(args.wheel),args.pct,args.start,end)
    args.output.write_text(json.dumps(data, allow_nan=False))
