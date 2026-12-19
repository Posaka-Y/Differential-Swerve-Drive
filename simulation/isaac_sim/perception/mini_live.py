"""Measure live JPEG detection on Linux. With --preview, stdout is annotated MJPEG."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import resource
import sys
import time

import cv2 as cv
import numpy as np

from .live_targets import overlay, label, COLORS
from .held_ball import HoldTracker, observe
from .floor_balls import locate
from .basket_center import locate_basket


def system_cpu():
    ticks = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    return np.array([sum(ticks), ticks[3]+ticks[4]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--seconds', type=float, default=0)
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--fast', action='store_true')
    parser.add_argument('--reduced', action='store_true')
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--preview-hz', type=float, default=10)
    parser.add_argument('--interval', type=float, default=10)
    args = parser.parse_args()
    if min(args.threads, args.preview_hz, args.interval) <= 0:
        parser.error('threads, preview rate and interval must be positive')
    cv.setNumThreads(args.threads)
    tracker = HoldTracker()
    holds = Counter()
    previews = 0
    temp = next((p.parent/'temp1_input' for p in Path('/sys/class/hwmon').glob('*/name')
                 if p.read_text().strip() == 'k10temp'), None)
    last = None
    next_preview = 0
    mode = cv.IMREAD_REDUCED_COLOR_2 if args.reduced else cv.IMREAD_COLOR
    fps = cpu = 0
    now = time.monotonic
    start = window = active = now()
    base, usage = system_cpu(), time.process_time()
    samples = []
    while True:
        files = sorted(args.directory.glob('*.jpg'))
        if len(files) < 2 or files[-2] == last:
            if now()-active > 2:
                sys.exit('Camera frame timeout')
            time.sleep(.002)
            continue
        last = files[-2]
        active = now()
        try:
            if time.time()-last.stat().st_mtime > 1:
                sys.exit('Stale camera input')
            frame = cv.imdecode(np.frombuffer(last.read_bytes(), np.uint8), mode)
        except FileNotFoundError:
            continue
        if frame is None:
            continue
        decoded = now()
        held = tracker.update(observe(frame), active)
        holds[held] += 1
        if args.preview and active >= next_preview:
            previews += 1
            next_preview = max(next_preview + 1/args.preview_hz, active) if next_preview else active + 1/args.preview_hz
            img, balls, basket = overlay(frame, fast=args.fast, reduced=args.reduced)
            label(img, (210,724), f"MINI PC   {fps:.1f} FPS   CPU {cpu:.1f}%   BALLS {len(balls)}   RIM {int(bool(basket))}", (130,230,80))
            label(img, (100, 14), 'GRIP   '+held.upper(), COLORS.get(held, (160,160,160)))
            data = cv.imencode('.jpg', img, [cv.IMWRITE_JPEG_QUALITY, 85])[1]
            sys.stdout.buffer.write(data.tobytes())
            sys.stdout.buffer.flush()
        else:
            balls, basket = locate(frame, reduced=args.reduced), locate_basket(frame, fast=args.fast, reduced=args.reduced)
        end = now()
        samples.append([(decoded-active)*1000, (end-active)*1000, len(balls), int(bool(basket))])
        dt = end-window
        done = args.seconds > 0 and end-start >= args.seconds
        if dt >= args.interval or done:
            ticks, proc = system_cpu(), time.process_time()
            total, idle = ticks-base
            fps = len(samples)/dt
            cores = (proc-usage)/dt
            cpu = 100*cores/os.cpu_count()
            a = np.array(samples)
            stats = dict(preview=args.preview, fast=args.fast, reduced=args.reduced, threads=args.threads, seconds=dt, frames=len(a), fps=fps,
                         grip=dict(holds), preview_fps=previews/dt, process_cores=cores, process_pct=cpu, host_pct=100*(1-idle/total),
                         peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                         decode_ms=float(a[:,0].mean()), work_ms_p50=float(np.median(a[:,1])),
                         work_ms_p95=float(np.percentile(a[:,1],95)),
                         frames_with_balls=int((a[:,2]>0).sum()), frames_with_rim=int(a[:,3].sum()),
                         tctl_c=int(temp.read_text())/1000 if temp else None)
            print(json.dumps(stats, default=float), file=sys.stderr, flush=True)
            holds.clear()
            previews = 0
            samples.clear()
            base, usage, window = ticks, proc, end
        if done:
            break


if __name__ == '__main__':
    try:
        main()
    except BrokenPipeError:
        pass
