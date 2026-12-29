"""Fit inverse radial scaling to horizontal ticks. Not a full intrinsic calibration."""
import numpy as np
import json
from pathlib import Path
root = Path(__file__).parent
rows = []
for name in ['upper','middle']:
    d = json.loads((root/f'ruler-{name}.json').read_text())
    x = np.array(d['image_x_px'])-1343.5
    r2 = (x*x+(d['line_y_px']-759.5)**2)/1344**2 if 'line_y_px' in d else (x*x+(320-759.5)**2)/1344**2
    m = np.array(d['mm'])
    A = np.column_stack([m,np.ones(len(m))])
    # Remove offset and slope separately for each ruler placement.
    B = np.column_stack([x,x*r2,x*r2**2,x*r2**3])
    rows.append((B-A@np.linalg.lstsq(A,B,rcond=None)[0],B,A))
for n in [1,2,3]:
    for train in [[0],[1],[0,1]]:
        b = np.vstack([rows[i][0] for i in train])
        k = np.r_[1,np.linalg.lstsq(b[:,1:n+1],-b[:,0],rcond=None)[0]]
        print(n,train,k)
        for residual,B,A in rows:
            for p in [np.ones(1),k]:
                scale = abs(np.linalg.lstsq(A,B[:,:len(p)]@p,rcond=None)[0][0])
                error = residual[:,:len(p)]@p/scale
                print(round(float(np.mean(error**2)**.5),3),round(float(max(abs(error))),3),end=' / ')
            print()
