"""Plot a completed pickup braking sweep and its captured camera poses."""
import argparse
import json
from pathlib import Path

import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from perception.circle_detector import detect_supply_balls
from pickup_braking_trials import camera_frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    rows = json.loads(args.results.read_text())
    passing = [r for r in rows if r['arm_route'] and not r['swapped']]
    clear = [r for r in rows if r['reacquired'] and r['min_boundary_m']>0 and r['min_timber_box_gap_m']>0]
    sample = max(passing or clear or [r for r in rows if r['stopped']],key=lambda r:r.get('stop_candidates',0))
    for row in rows:
        row['minimum_m'] = min(row['min_boundary_m'],row['min_timber_box_gap_m'])

    plt.rcParams.update({'font.family':'Noto Sans CJK JP','font.size':11,
                         'axes.spines.top':False,'axes.spines.right':False})
    fig = plt.figure(figsize=(10,8.4),layout='constrained',facecolor='white')
    grid = fig.add_gridspec(3,2,height_ratios=[.9,.9,1.05])
    fig.suptitle('同色2球の探索走行と制動',fontsize=20,weight='bold')
    for index,(key,label) in enumerate([('minimum_m','木枠・禁止境界との最小すき間 [mm]'),
                                       ('brake_path_m','制動指令後の累積移動距離 [mm]')]):
        ax = fig.add_subplot(grid[index,:])
        for phase,group in sorted((p,[r for r in rows if r['phase_ms']==p])
                                  for p in {r['phase_ms'] for r in rows}):
            group.sort(key=lambda r:r['command_m_s'])
            x = [r['command_m_s'] for r in group]
            y = [1000*r.get(key,float('nan')) for r in group]
            ax.plot(x,y,marker='o' if phase==0 else 's',markersize=5,
                    linestyle='-' if phase==0 else '--', label=f'撮影位相 {phase} ms')
        ax.axhline(0,color='#333333',linewidth=.9)
        if index == 0 and ax.get_ylim()[0]<0:
            ax.axhspan(ax.get_ylim()[0],0,color='#fae9e6',zorder=-1)
        ax.grid(axis='y',alpha=.22)
        ax.set_ylabel(label)
        ax.set_xlabel('車体速度指令 [m/s]')
        if index==0:
            ax.legend(frameon=False,ncol=2)
    for i,(key,title) in enumerate([('exposure_link','走行中の初回検出'),('stop_link','停止後の再観測')]):
        view,_ = camera_frame(np.array(sample[key]),0.)
        rgb = view.rgb.copy()
        for candidate in detect_supply_balls(rgb):
            center = tuple(round(n) for n in candidate['center_px'])
            cv2.circle(rgb,center,round(candidate['radius_px'])+2,(251,245,176),2,cv2.LINE_AA)
        ax = fig.add_subplot(grid[2,i])
        ax.imshow(rgb)
        ax.set_title(f'{title}　{sample["command_m_s"]:.2f} m/s・位相 {sample["phase_ms"]} ms',fontsize=11)
        ax.axis('off')
    fig.savefig(args.output,dpi=155)
    plt.close(fig)


if __name__ == '__main__':
    main()
