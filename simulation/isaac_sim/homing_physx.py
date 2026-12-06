"""Exercise the F405 homing core against the fixed-base 11/28 PhysX model."""
import argparse
import ctypes as ct
import json
import math
from pathlib import Path
import traceback

import numpy as np

from drive import LOWERED_LIDAR_ASSET as DEFAULT_ASSET, DEFAULT_URDF, DT, RPM_PER_RAD_S, start_app
from upper_actuator import Actuators, HERE, mounted_view
from upper_motion import JOINT_NAMES, LINKS, UpperBody, load_limit_profile

BYTE = ct.c_uint8 * 24
VEC = ct.c_float * 3
CLEARANCE = .005
# Lower/upper mechanical overtravel beyond CAD contact, virtual switch release hysteresis.
OVERTRAVEL = np.array([math.radians(.25), .001, .001])
HYSTERESIS = np.array([math.radians(.08), .0002, .0002])
# J501..J506, lower coordinate is the extension switch for R.
BITS = ((0, 1), (2, 3), (5, 4))
CASES = {
    "near": [-352., .180, .280, 0.],
    "extended": [-130., .025, -.045, .060],
    "z_pressed": [-240., .2016, .160, .030],
    "rail_overlap": [-166., -.094, .003, .060],
}


def switch_mask(q, edges, mask):
    for axis, pair in enumerate(BITS):
        for side, bit in enumerate(pair):
            penetration = (q[axis]-edges[axis, side]) * (-1 if side == 0 else 1)
            threshold = -HYSTERESIS[axis] if mask & (1 << bit) else 0.
            if penetration >= threshold:
                mask |= 1 << bit
            else:
                mask &= ~(1 << bit)
    return mask


def feedback(q, speed, start, travel):
    data = BYTE()
    for axis in range(3):
        angle = (q[axis]-start[axis])/travel[axis]
        omega = speed[axis]/travel[axis]
        if axis < 2:
            if abs(angle) >= 32 or abs(omega) >= 50:
                raise ValueError("DM feedback outside configured mapping")
            pos = round((angle/32 + 1)*32767.5)
            vel = round((omega/50 + 1)*2047.5)
            i = axis*8
            data[i:i+5] = [0x11+axis, pos>>8, pos&255, vel>>4, (vel&15)<<4]
        else:
            rotor = round(angle*36/math.tau*8192) % 8192
            rpm = round(omega*36*RPM_PER_RAD_S) & 65535
            data[16:20] = [rotor>>8, rotor&255, rpm>>8, rpm&255]
    return data


def output_torque(data):
    dm = [(((data[i+6]&15)*256+data[i+7])/2047.5-1)*8 for i in (0, 8)]
    amps = int.from_bytes(bytes(data[20:22]), 'big', signed=True)/1000
    return np.array([*dm, amps*.18])  # DJI M2006 P36 output torque constant, Nm/A.


class Clearance:
    """Certify each interpolated 1 ms motion using a displacement bound."""
    def __init__(self, body, mesh):
        self.body = body
        self.mesh = mesh
        self.radius = max(body.rotation_radius, mesh.rotation_radius)
        self.anchor = None
        self.gap = 0.

    def check(self, q):
        if self.anchor is not None:
            delta = np.abs(q-self.anchor)
            bound = 2*(self.radius*delta[0]+sum(delta[1:]))
            if self.gap-bound > CLEARANCE:
                return True
            # The preceding 1 ms segment may leave the last certified envelope.
            if (self.mesh.segment_blocked(self.previous, q, CLEARANCE) or
                    self.body.segment(self.previous, q, CLEARANCE)):
                return False
        self.gap = min(self.mesh.midpoint_gap(q, .08), self.body.gap(q)[0])
        self.anchor = q.copy()
        return self.gap > CLEARANCE


def trial(start, body, model, edges, mesh, lib):
    guard = Clearance(body, mesh)
    if not guard.check(start):
        return {"result": "initial_collision_guard"}
    guard.previous = start.copy()
    with mounted_view(DEFAULT_ASSET, body) as (view, engine):
        ids = np.array([0], np.int32)
        joints = [view.shared_metatype.dof_names.index(n) for n in (*JOINT_NAMES,"gripper_link")]
        driven = joints[:3]
        pos = view.get_dof_positions().copy()
        pos[0,joints] = start
        view.set_dof_positions(pos,ids)
        view.set_dof_velocities(np.zeros_like(pos),ids)
        view.set_dof_position_targets(pos,ids)
        effort = np.zeros_like(pos)
        gravity = view.get_gravity_compensation_forces()[0,driven]
        bias = float(gravity[1]*model.travel[1]/model.efficiency[1])
        homes = [edges[0,0],edges[1,1],edges[2,1]]
        if not lib.homing_init(VEC(*homes),bias):
            raise RuntimeError(f"Invalid bench configuration Z bias={bias}")
        mask = 0
        state = None
        events = []
        tx, calibrated = BYTE(), VEC()
        peak = np.zeros(3)
        peak_travel = np.zeros(3)
        for tick in range(75000):
            q = view.get_dof_positions()[0,joints].astype(float)
            speed = view.get_dof_velocities()[0,driven].astype(float)
            if not np.isfinite(q).all() or not np.isfinite(speed).all():
                raise ValueError("Invalid physics state")
            if not guard.check(q):
                raise RuntimeError(f"Collision at {tick} ms: {q}")
            guard.previous = q
            mask = switch_mask(q,edges,mask)
            peak_travel = np.maximum(peak_travel,np.maximum(edges[:,0]-q[:3],q[:3]-edges[:,1]))
            code = lib.homing_tick(feedback(q,speed,start,model.travel),mask,(tick+1)*1000,tx,calibrated)
            if code != state:
                events.append(dict(ms=tick,state=code,mask=mask,q=q.tolist(),speed=speed.tolist()))
                state = code
                print(f"t={tick*DT:.3f}s state={state} q={q[:3].round(5)} contacts={mask:#04x}", flush=True)
            elif tick % 5000 == 0:
                print(f"t={tick*DT:.1f}s theta={np.rad2deg(q[0]):.1f} deg "
                      f"Z={q[1]*1000:.1f} R={q[2]*1000:.1f} mm", flush=True)
            if code == 37:
                error = np.abs(np.array(calibrated)-q[:3])
                if np.any(error > [math.radians(.3),.001,.001]):
                    raise RuntimeError(f"Reference error {error}")
                if sum(e["state"] in (2,12,22) for e in events) != 6:
                    raise RuntimeError("Missing contact events")
                from plan_arm_tip import PathResult, check_reference

                # A separate simulated XYZ request after HOME_DONE. Clamp only
                # sub-micrometre solver drift at the gripper's physical stops.
                opening = float(np.clip(q[3], *body.gripper_limits))
                if abs(opening-q[3]) > 1e-6:
                    raise RuntimeError("Gripper outside its physical limits")
                goal = [math.radians(-210), .10, .12, opening]
                xyz = body.world(goal)[LINKS[-1]][:3, 3]
                path = PathResult()
                lib.homing_plan.argtypes = [ct.c_uint, ct.c_float, VEC, ct.POINTER(PathResult)]
                if not lib.homing_plan((tick+1)*1000, opening, VEC(*xyz), ct.byref(path)):
                    raise RuntimeError("Planner rejected the calibrated home pose")
                route = [path.waypoint[i].array() for i in range(path.count)]
                np.testing.assert_allclose(route[0][:3], list(calibrated), atol=1e-7, rtol=0)
                check_reference(body, mesh, route, xyz)
                return dict(result="homed",time_s=tick*DT,events=events,
                            planned_path_si=[p.tolist() for p in route],
                            reference_error_si=error.tolist(),peak_overtravel_si=peak_travel.tolist(),
                            peak_output_torque_nm=peak.tolist(),z_bias_nm=bias)
            if code < 0 or code%10 == 8:
                raise RuntimeError(f"Homing fault at {tick} ms, recent events {events[-3:]}, Z bias={bias}")
            torque = output_torque(tx)
            peak = np.maximum(peak,np.abs(torque))
            effort[0,driven] = torque*model.efficiency/model.travel - model.drag*speed
            view.set_dof_actuation_forces(effort,ids)
            engine.simulate(DT,(tick+1)*DT)
            engine.fetch_results()
    raise RuntimeError(f"Timeout: {events[-3:]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--case",choices=CASES,action="append")
    args = parser.parse_args()
    lib = ct.CDLL(str(args.library.resolve()))
    lib.homing_init.argtypes = [VEC,ct.c_float]
    lib.homing_tick.argtypes = [BYTE,ct.c_uint,ct.c_uint,BYTE,VEC]
    profile = load_limit_profile(HERE/"upper_limits_2026-11-28.json",DEFAULT_URDF,DEFAULT_ASSET)
    body = UpperBody(DEFAULT_URDF,{"limit_profile":profile})
    contact = profile["contact_estimates"]
    edges = np.array([[math.radians(contact[k]["cad_contact_deg_approx"]) for k in ("J501","J502")],
                      [contact[k]["cad_contact_m"] for k in ("J503","J504")],
                      [contact[k]["cad_contact_m"] for k in ("J506","J505")]])
    # Bench-only overlay: the normal operating limits end before the switches.
    body.limits[:] = edges + np.column_stack((-OVERTRAVEL, OVERTRAVEL))
    model = Actuators(json.loads((HERE/"upper_actuators.json").read_text()),.2)
    app = start_app()
    status = 0
    try:
        from pxr import Usd
        from arm_collision import ArmChassisClearance
        stage = Usd.Stage.Open(str(DEFAULT_ASSET))
        mesh = ArmChassisClearance(stage.GetDefaultPrim(), body)
        results = {}
        for name in args.case or CASES:
            start = np.array(CASES[name])
            start[0] = np.deg2rad(start[0])
            result = trial(start,body,model,edges,mesh,lib)
            expected = "initial_collision_guard" if name == "rail_overlap" else "homed"
            if result["result"] != expected:
                raise RuntimeError(f"{name}: expected {expected}, got {result}")
            results[name] = result
            print(name,result["result"],result.get("time_s"),flush=True)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")
    except Exception:
        traceback.print_exc()
        status = 1
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
