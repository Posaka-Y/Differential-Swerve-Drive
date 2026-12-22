"""Visual evidence at the suction lip only. Never a vacuum or motion interlock."""
import cv2
import numpy as np

# Sample both sides of the curved lip in 1344x760 coordinates. Search vertically
# for a dark-to-light transition to accommodate the observed nozzle travel.
DX = np.arange(-132, 133, 4)
X = 678 + DX
Y = np.rint(137 + np.sqrt(205**2 - DX**2) - 205).astype(int)
SHIFTS = np.arange(-35, 23, 2)


def observe(frame):
    if frame.shape[:2] == (1520,2688):
        roi = cv2.resize(frame[:440, 1040:1680], (320,220), interpolation=cv2.INTER_AREA)
    elif frame.shape[:2] == (760,1344):
        roi = frame[:220,520:840]
    else:
        raise ValueError('expected AK native or half resolution')
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    x = X-520
    rows = Y+SHIFTS[:,None]
    value = hsv[:,:,2].astype(np.int16)
    contrast = value[rows+8,x]-value[rows-8,x]
    dark = value[rows-10,x] < 105
    fit = np.mean((contrast > 32) & dark, axis=1)
    i = np.argmax(fit)
    if fit[i] < .68:
        return 'unknown'
    y = rows[i]+np.arange(7,30,3)[:,None]
    h, s, v = hsv[y,x].transpose(2,0,1)
    chroma = (s > 85) & (v > 50)
    for color, hue in [('red', (h <= 14) | (h >= 166)), ('blue', (h >= 94) & (h <= 138))]:
        covered = np.mean(hue & chroma, axis=0) >= .5
        if all(part.mean() >= .65 for part in np.array_split(covered, 3)):
            return color
    return 'empty' if chroma.mean() < .18 else 'unknown'


class HoldTracker:
    """Require three consistent frames, invalidating immediately on change."""
    def __init__(self):
        self.last = 'unknown'
        self.count = 0
        self.stamp = None

    def update(self, evidence, stamp):
        if self.stamp is None or not 0 < stamp-self.stamp < .25 or evidence != self.last:
            self.count = 0
        self.stamp = stamp
        self.last = evidence
        self.count += 1
        return evidence if self.count >= 3 else 'unknown'
