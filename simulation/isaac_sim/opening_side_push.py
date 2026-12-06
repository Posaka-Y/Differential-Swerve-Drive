"""Repeat the red start-zone side push and score floor balls near the third trench."""
import argparse
import csv
from pathlib import Path

import mujoco
import numpy as np

from camp_deposit_bench import Field, HEIGHT, RADIUS, RIM

DT = .002
START = np.array([.388, 3.462])
GATE = np.array([1.55, 2.481])
# Low-height CAD footprint bounds at 33.8 mm base height, approximated by solid sides.
LOW = np.array([-.342, -.318])
HIGH = np.array([.333, .355])


def vec(a):
    return ' '.join(f'{x:.8f}' for x in a)


def model(field, rolling):
    def box(lo, hi):
        return f'<geom type="box" pos="{vec((lo+hi)/2)}" size="{vec((hi-lo)/2)}"/>'

    walls = ''.join(box(lo,hi) for lo,hi in field.walls[:16])
    camps = ''.join(f'<geom type="cylinder" pos="{vec(p+[0,0,HEIGHT/2])}" size="{RIM} {HEIGHT/2}"/>'
                    for p in field.camps.values())
    balls = ''.join(f'<body name="{name}" pos="{vec(p)}"><freejoint/><geom name="{name}" '
                    f'type="sphere" size="{RADIUS}" mass=".03"/></body>'
                    for name,p in sorted(field.supplies.items()) if name.startswith('Red'))
    xml = f'''<mujoco><option timestep="{DT}" cone="elliptic"/>
    <default><geom friction=".5 .001 .001" condim="6"/></default>
    <worldbody><geom name="floor" priority="1" friction=".5 .001 {rolling}" type="plane" size="8 8 .01"/>{walls}{camps}
    <body name="chassis" pos="{vec([*START,0])}">
    <joint type="slide" axis="1 0 0"/><joint type="slide" axis="0 1 0"/>
    <geom name="side" type="box" mass="30" pos="{vec([*((LOW+HIGH)/2),.057])}"
    size="{vec([*((HIGH-LOW)/2),.055])}"/></body>{balls}</worldbody></mujoco>'''
    return mujoco.MjModel.from_xml_string(xml)


def advance_path(start, end, speed):
    delta = end-start
    # Smooth ramp at each end, peak speed specified by the caller.
    ticks = max(1,int(np.ceil(1.5*np.linalg.norm(delta)/(speed*DT))))
    for i in range(ticks):
        u = i/ticks
        yield start+(u*u*(3-2*u))*delta, (6*u*(1-u)/(ticks*DT))*delta


def trial(m, field, seed, angle):
    data = mujoco.MjData(m)
    rng = np.random.default_rng(seed)
    names = sorted(k for k in field.supplies if k.startswith('Red'))
    positions = data.qpos[2:].reshape(-1,7)
    positions[:,:2] += rng.uniform(-.004,.004,(len(names),2))
    initial = positions[:,:2].copy()
    touched = set()
    side_hits = set()
    last_contact = {}
    blockers = set()
    chassis = m.geom('side').id
    ball_geoms = {m.geom(name).id:i for i,name in enumerate(names)}
    blocked = False
    max_lift = 0.
    end = np.array([1.52, START[1]-(1.52-START[0])*np.tan(np.radians(angle))])
    exit_ok = False
    for stage,(a,b,speed) in enumerate([(START,end,.35),(end,GATE,.25)]):
        for xy,vel in advance_path(a,b,speed):
            data.qpos[:2] = xy-START
            data.qvel[:2] = vel
            mujoco.mj_step(m,data)
            for j,(g1,g2) in enumerate(data.contact.geom):
                if chassis not in (g1,g2):
                    continue
                other = g2 if g1==chassis else g1
                if other not in ball_geoms:
                    blocked = True
                    for name,p in field.camps.items():
                        if np.linalg.norm(data.contact.pos[j,:2]-p[:2]) < RIM+.01:
                            blockers.add(name)
                    if not blockers:
                        blockers.add('timber')
                else:
                    i = ball_geoms[other]
                    last_contact[i] = (data.time,positions[i,:2].copy(),
                                       data.qvel[2:].reshape(-1,6)[i,:2].copy())
                    if stage==0:
                        touched.add(i)
                        normal = data.contact.frame[j,:3]
                        if abs(normal[0]) > .9:
                            side_hits.add(i)
            max_lift = max(max_lift,float(positions[:,2].max()-RADIUS))
        if stage==0:
            exit_ok = not blocked and end[0]+LOW[0] > 1.088+RADIUS
    # Candidates at the approach pose. A radial band only; arm IK and camera
    # confirmation are separate. Exclude the rectangular chassis footprint.
    at_gate = positions[:,:2].copy()
    gate_speed = np.linalg.norm(data.qvel[2:].reshape(-1,6)[:,:2],axis=1)
    gate_time = data.time
    stable = 0
    for _ in range(round(8/DT)):
        data.qpos[:2] = GATE-START
        data.qvel[:2] = 0
        mujoco.mj_step(m,data)
        stable = stable+1 if np.max(np.linalg.norm(data.qvel[2:].reshape(-1,6)[:,:2],axis=1))<.01 else 0
        if stable>=round(.25/DT):
            break
    result = []
    for i,name in enumerate(names):
        xy = at_gate[i]
        offset = xy-GATE
        outside = np.linalg.norm(np.maximum(np.maximum(LOW-offset,offset-HIGH),0)) > RADIUS
        candidate = bool(i in touched and outside and .37<=np.linalg.norm(offset)<=.49)
        hit_time,release,velocity = last_contact.get(i,(None,[None,None],[None,None]))
        result.append(dict(last_drive_contact_s=hit_time, contact_x=release[0],contact_y=release[1],
                           contact_vx=velocity[0],contact_vy=velocity[1], side_hit=i in side_hits,
                           gate_time_s=gate_time, gate_speed_m_s=gate_speed[i],
                           final_x=positions[i,0],final_y=positions[i,1],settled=stable>=round(.25/DT),
                           blocked_by='/'.join(sorted(blockers)),seed=seed, angle_deg=angle, ball=name, start_x=initial[i,0],
                           start_y=initial[i,1], gate_x=xy[0],gate_y=xy[1],
                           touched=i in touched, candidate=candidate, exit_ok=exit_ok,
                           chassis_clear=not blocked, max_rise_mm=1000*max_lift))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--seeds',type=int,default=16)
    args = parser.parse_args()
    if args.seeds<1:
        parser.error('seeds must be positive')
    field = Field()
    with args.output.open('w',newline='') as out:
        writer = None
        for rolling in (.0003,.001,.003):
            m = model(field,rolling)
            for angle in (24,36,48):
                exits = clear = candidates = grounded = 0
                for seed in range(args.seeds):
                    rows = trial(m,field,seed,angle)
                    for row in rows:
                        row['rolling_friction_m'] = rolling
                    if writer is None:
                        writer = csv.DictWriter(out,fieldnames=rows[0].keys())
                        writer.writeheader()
                    writer.writerows(rows)
                    exits += rows[0]['exit_ok']
                    clear += rows[0]['chassis_clear']
                    ground = rows[0]['max_rise_mm']<=1
                    grounded += ground
                    candidates += ground and rows[0]['chassis_clear'] and any(r['candidate'] for r in rows)
                print(rolling,angle,'exit/clear/ground/candidate',exits,clear,grounded,candidates,flush=True)


if __name__=='__main__':
    main()
