"""Overlay observed floor balls and supported rim sectors on the latest AK-Camera frame."""
import argparse
import subprocess
import time
from pathlib import Path

import cv2 as cv
import numpy as np

from .basket_center import locate_basket
from .floor_balls import locate, CENTER, FOCAL, RADIUS

RIM = (50, 227, 255)
WHITE = (250, 250, 250)
INK = (30, 23, 17)
COLORS = {'red': (75, 85, 255), 'blue': (255, 178, 45)}


def project(xy, depth):
    """Invert the measured radial correction inside the sensor, then downsample."""
    ideal = np.asarray(xy)*FOCAL/depth
    p = ideal.copy()
    for _ in range(6):
        r2 = np.minimum(np.sum(p*p, axis=-1, keepdims=True)/1344**2, 1.34)
        p = ideal/(1-.08588034*r2+.05206947*r2**2)
    return np.rint((p+CENTER-.5)/2).astype(np.int32)


def label(img, xy, text, color):
    width = cv.getTextSize(text, cv.FONT_HERSHEY_SIMPLEX, .54, 1)[0][0]+22
    x = int(np.clip(xy[0]-width//2, 4, 1340-width))
    y = int(np.clip(xy[1], 4, 726))
    cv.rectangle(img, (x,y), (x+width,y+28), INK, -1)
    cv.rectangle(img, (x,y), (x+4,y+28), color, -1)
    cv.putText(img, text, (x+11,y+20), cv.FONT_HERSHEY_SIMPLEX, .54, WHITE, 1, cv.LINE_AA)


def target(img, pos, color):
    for ink, width in [(INK, 4), (WHITE, 2)]:
        cv.drawMarker(img, pos, ink, cv.MARKER_CROSS, 34, width, cv.LINE_AA)
    cv.circle(img, pos, 11, color, 2, cv.LINE_AA)


def offset(row):
    return np.array([-row['image_left_mm'], -row['image_up_mm']])


def caption(kind, xy):
    x, y = xy
    return f"{kind}   {'R' if x>=0 else 'L'} {abs(x):.0f}   {'D' if y>=0 else 'U'} {abs(y):.0f} mm"


def overlay(frame, height=524.4, rim_height=350., diameter=295., *, fast=False):
    contours, sectors = [], []
    balls = locate(frame, height, contours=contours)
    basket = locate_basket(frame, height, rim_height, diameter, segments=sectors, fast=fast)
    img = cv.resize(frame, (1344,760), interpolation=cv.INTER_AREA)
    shade = img.copy()
    for row, con in zip(balls, contours):
        cv.drawContours(shade, [con//2], -1, COLORS[row['color']], -1)
    if basket:
        xy = offset(basket)
        depth = height-rim_height
        theta = np.deg2rad(np.arange(361))
        unit = np.column_stack([np.cos(theta), np.sin(theta)])
        outer = project(xy+unit*diameter/2, depth)
        inner = project(xy+unit*(diameter/2-6), depth)
        for i in np.flatnonzero(sectors):
            cv.fillConvexPoly(shade, np.array([outer[i],outer[i+1],inner[i+1],inner[i]]), RIM)
            cv.line(img, outer[i], outer[i+1], RIM, 3, cv.LINE_AA)
    cv.addWeighted(shade, .38, img, .62, 0, img)
    for row, con in zip(balls, contours):
        color = COLORS[row['color']]
        point = project(offset(row), height-RADIUS)
        cv.drawContours(img, [con//2], -1, color, 2, cv.LINE_AA)
        target(img, point, color)
        label(img, (point[0], point[1]+62), caption(row['color'].upper(), offset(row)), color)
    if basket:
        point = project(xy, depth)
        if np.all(point >= 16) and np.all(point < [1328,744]):
            target(img, point, RIM)
            label(img, point+[0,30], caption('RIM', xy), RIM)
        else:
            origin = np.array([672,380])
            vec = point-origin
            direction = vec/np.linalg.norm(vec)
            tip = origin+vec/np.max(np.abs(vec)/[650,354])
            for ink, thick in [(INK,8),(RIM,4)]:
                cv.arrowedLine(img, np.int32(tip-64*direction), np.int32(tip), ink,
                               thick, cv.LINE_AA, tipLength=.32)
            label(img, tip-100*direction+[0, -50 if tip[1] > 100 else 15], caption('RIM', xy), RIM)
    cv.drawMarker(img, (672,380), INK, cv.MARKER_CROSS, 18, 3)
    cv.drawMarker(img, (672,380), WHITE, cv.MARKER_CROSS, 18, 1)
    return img, balls, basket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--height-mm', type=float, default=524.4)
    parser.add_argument('--rim-height-mm', type=float, default=350.)
    parser.add_argument('--diameter-mm', type=float, default=295.)
    args = parser.parse_args()
    cv.setNumThreads(4)
    command = ['gst-launch-1.0','-q','fdsrc','!','rawvideoparse','format=bgr',
               'width=1344','height=760','!','videoconvert','!','ximagesink','sync=false']
    last = None
    start = time.monotonic()
    fps = count = 0
    with subprocess.Popen(command, stdin=subprocess.PIPE) as viewer:
        try:
            while viewer.poll() is None:
                files = sorted(args.directory.glob('*.jpg'))
                if len(files) < 2 or files[-2] == last:
                    if time.monotonic()-start > 3:
                        break
                    time.sleep(.005)
                    continue
                last = files[-2]
                try:
                    if time.time()-last.stat().st_mtime > 1:
                        break
                    frame = cv.imdecode(np.frombuffer(last.read_bytes(), np.uint8), cv.IMREAD_COLOR)
                except FileNotFoundError:
                    continue
                if frame is None:
                    continue
                img, balls, basket = overlay(frame, args.height_mm, args.rim_height_mm, args.diameter_mm)
                count += 1
                elapsed = time.monotonic()-start
                if elapsed >= 1:
                    fps = round(count/elapsed)
                    start, count = time.monotonic(), 0
                status = f"BALLS {len(balls)}    RIM " + (f"{basket['paired_arc_deg']} deg" if basket else "--")
                label(img, (140,724), status+f"    {fps} FPS", (138,231,86))
                viewer.stdin.write(img.tobytes())
        except (BrokenPipeError, KeyboardInterrupt):
            pass


if __name__ == '__main__':
    main()
