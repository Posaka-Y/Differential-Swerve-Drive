"""Diagnostic motor trace; derived velocity is not ground truth."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('motor',type=Path);p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
if a.output.exists():raise FileExistsError(a.output)
rows=[json.loads(s) for s in (a.motor/'motor.jsonl').read_text().splitlines()]
r=[s for s in rows if 'segment' in s]
t=np.array([s['host_perf_counter_ns'] for s in r],dtype=float)/1e9;t-=t[0]
q=np.array([s['actual_rad']-s['origin_rad'] for s in r])
ref=np.array([s['swing_command_rad'] for s in r])
grid=np.arange(0,t[-1],.02)
v=savgol_filter(np.interp(grid,t,q),7,2,deriv=1,delta=.02)
fig,axs=plt.subplots(4,1,figsize=(10,9),sharex=True)
axs[0].plot(t,np.degrees(ref),'--',label='reference');axs[0].plot(t,np.degrees(q),label='actual')
axs[0].set_ylabel('Angle (deg)');axs[0].legend(loc='upper right')
axs[1].plot(t,np.degrees(q-ref));axs[1].axhline(.5,color='r',ls=':',lw=.8);axs[1].axhline(-.5,color='r',ls=':',lw=.8)
axs[1].set_ylabel('Error (deg)')
axs[2].plot(t,[s['swing_velocity_cmd_radps'] for s in r],'--',label='reference')
axs[2].plot(grid,v,label='derived actual');axs[2].set_ylabel('Velocity (rad/s)');axs[2].legend(loc='upper right')
axs[3].plot(t,[s['current_a'] for s in r]);axs[3].set_ylabel('Current (A)');axs[3].set_xlabel('Host elapsed time (s)')
for ax in axs:ax.grid(alpha=.25)
fig.suptitle(a.motor.name+' | velocity: SavGol 7 samples, 50Hz, polynomial 2')
fig.tight_layout();fig.savefig(a.output,dpi=150);plt.close(fig)
