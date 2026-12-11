#!/usr/bin/env python3
"""CANable manual bench adapter; default is output-disabled monitoring.

--run requires --external-power-bench: central power/ESTOP/ODOM are absent from
this temporary topology. Physical motor power is controlled externally.
"""
import argparse
import sys
import ctypes as ct
import dataclasses
import json
import math
import select
import signal
import struct
import time
from pathlib import Path
from dataclasses import replace
from collections import deque
from contextlib import nullcontext
import can
from can.interfaces.slcan import slcanBus
from dualsense_control import ControlConfig, DualSenseMapper, DualSenseReader, response_curve
from rc_timing import TimingTrace, TimedLog, AsyncWriter
import logio
import tuning
from odom_feedback import OdomFeed, YawFeedback
from auto_straight import (AutoReturn, AutoStraight, GroundSteer, GuardStop, Limits, RETURN_APPROACH_RPM,
                           RETURN_MAX_RPM, controller_fingerprint, load_plan)
from float_profile import FloatProfile, load_pose_feedback, load_profile, load_trajectory_follower
GROUNDED_PROFILE_MAX_RPM = 320
from local_pose import load_reference
import socket
from central_v2_rc import CentralV2Bus

ROOT = Path(__file__).resolve().parents[2]
STATE = struct.Struct('<QQQIIIiiiiiHHI')

class SpeedLimiter:
    """Command limit: D-pad right +10%, left -10% per new press (10-100%, start 20%).
    Keys already held at connection do not change it."""
    def __init__(self, initial_percent=20):
        self.percent = initial_percent
        self.released = False
    def update(self, connected, dpad_x):
        if not connected:
            self.released = False
        elif dpad_x == 0:
            self.released = True
        elif self.released:
            self.change_step(1 if dpad_x > 0 else -1)
            self.released = False
        return self.percent / 100.0

    def change_step(self, direction):
        self.percent = max(10, min(100, self.percent + 10 * direction))

    def set_full(self):
        self.percent = 100

    def wheel_limit_rpm(self, full_scale_rpm):
        return full_scale_rpm * self.percent / 100.0

WHEEL_MAX_RPM = 469.0 * 32.0 / 11.0
LINEAR_MAX_MPS = WHEEL_MAX_RPM * 2.0 * math.pi * .0325 / 60.0

class HighSpeedLimiter(SpeedLimiter):
    """Start at 15 rpm and step up through the selected relay range."""

    levels_rpm = (15, 30, 40, 60, 90, 120, 180, 300, 450, 600, 750, 900, 1050, 1200)

    def __init__(self, full_scale_rpm=600):
        self.levels = (*[rpm for rpm in self.levels_rpm if rpm < full_scale_rpm], full_scale_rpm)
        self.level = 0
        super().__init__(initial_percent=round(100 * self.levels[0] / self.levels[-1]))

    def change_step(self, direction):
        self.level = max(0, min(len(self.levels) - 1, self.level + direction))
        self.percent = round(100 * self.levels[self.level] / self.levels[-1])

    def set_full(self):
        self.level = len(self.levels) - 1
        self.percent = 100

    def wheel_limit_rpm(self, full_scale_rpm):
        return min(full_scale_rpm, self.levels[self.level])


def limit_wheel_targets(targets, cap_rpm):
    peak = max(abs(row[3]) for row in targets)
    if peak <= cap_rpm:
        return targets
    scale = cap_rpm / peak
    return [[angle, rate, accel, wheel * scale] for angle, rate, accel, wheel in targets]


def high_speed_parallel_input(wheel, angle, measured_wheels, previous_targets):
    """Reduce speed before applying an angled command above the proven range."""
    if wheel < 0:
        wheel = max(-600.0, wheel)
    if angle:
        wheel = min(600.0, wheel)
        if max(map(abs, (*measured_wheels, *(row[3] for row in previous_targets)))) > 600:
            angle = 0.0
    return wheel, angle


class StartSteeringAlignment:
    """Hold drive at zero while the first neutral R1 press aligns all three wheels."""

    TOLERANCE_DEG = 5.0  # tuning: start_alignment.tolerance_deg
    SETTLE_S = .15       # tuning: start_alignment.settle_s

    def __init__(self):
        self.requested_at = None
        self.aligned_since = None
        self.done = False

    def update(self, tick, steer_deg, *, deadman, neutral):
        if not deadman:
            self.requested_at = self.aligned_since = None
            return False
        if self.requested_at is None:
            if not neutral:
                return False
            self.requested_at = tick
        if any(abs(math.remainder(angle, 360)) > self.TOLERANCE_DEG for angle in steer_deg):
            self.aligned_since = None
        elif self.aligned_since is None:
            self.aligned_since = tick
        if neutral and self.aligned_since is not None and tick - self.aligned_since >= self.SETTLE_S:
            self.done = True
        elif tick - self.requested_at >= 5:
            raise RuntimeError('Manual steering did not reach the forward posture')
        return True


class StraightTravelRamp:
    """Settle the steering before straight travel and limit acceleration in either direction."""

    ACCEL_RPM_S = 400.0  # tuning: straight_ramp.accel_rpm_s

    def __init__(self):
        self.reset()

    def reset(self):
        self.alignment = StartSteeringAlignment()
        self.wheel_rpm = 0.0
        self.direction = 0

    def follow(self, demand):
        """Track angled travel so returning the stick to straight keeps the current speed.

        Steering must still settle before the speed rises again, but the drive is not
        cut to zero mid-motion just because the angled request ended.
        """
        if demand == 0:
            self.reset()
            return
        self.alignment = StartSteeringAlignment()
        self.direction = 1 if demand > 0 else -1
        self.wheel_rpm = abs(demand)

    def update(self, tick, dt, demand, steer_deg):
        if demand == 0:
            self.reset()
            return 0.0
        direction = 1 if demand > 0 else -1
        if self.direction != direction:
            self.reset()
            self.direction = direction
        if not self.alignment.done:
            self.alignment.update(tick, steer_deg, deadman=True, neutral=True)
            if not self.alignment.done:
                # From standstill wait at zero; when already moving, hold (never raise) the speed.
                self.wheel_rpm = min(self.wheel_rpm, abs(demand))
                return direction * self.wheel_rpm if self.wheel_rpm else 0.0
        self.wheel_rpm = min(abs(demand), self.wheel_rpm + self.ACCEL_RPM_S * dt)
        return direction * self.wheel_rpm


class ManualWheelRamp:
    """Slew the signed operator reference before heading and per-wheel guards."""

    ACCEL_RPM_S = 400.0
    DECEL_RPM_S = 800.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.wheel_rpm = 0.0
        self.alignment = StartSteeringAlignment()
        self.angle_deg = 0.0

    def update(self, demand, cap, tick, dt, *, permitted, steer_deg=None):
        if not permitted:
            self.reset()
            return 0.0
        self.wheel_rpm = max(-cap, min(cap, self.wheel_rpm))
        demand = max(-cap, min(cap, demand))
        reversing = self.wheel_rpm * demand < 0
        if reversing:
            demand = 0.0
        increasing = abs(demand) > abs(self.wheel_rpm)
        if steer_deg is None or demand == 0:
            self.alignment = StartSteeringAlignment()
        elif not self.alignment.done:
            self.alignment.update(tick, steer_deg, deadman=True, neutral=True)
            if increasing and not self.alignment.done:
                return self.wheel_rpm
        rate = self.ACCEL_RPM_S if increasing else self.DECEL_RPM_S
        change = rate * dt
        self.wheel_rpm += max(-change, min(change, demand - self.wheel_rpm))
        return self.wheel_rpm


class TopSpeedRun:
    """One operator-driven forward pull followed by a measured R1-release stop."""

    def __init__(self):
        self.started = False
        self.release = None
        self.peak_mps = 0.0
        self.sustained_mps = 0.0
        self.speed_window = deque()
    def observe(self, tick, pose):
        speed = math.hypot(pose.vx_mps, pose.vy_mps)
        self.peak_mps = max(self.peak_mps, speed)
        self.speed_window.append((tick, speed))
        while len(self.speed_window) > 1 and tick - self.speed_window[1][0] >= .5:
            self.speed_window.popleft()
        if tick - self.speed_window[0][0] >= .5:
            self.sustained_mps = max(self.sustained_mps, min(speed for _, speed in self.speed_window))

    def summary(self, tick, pose):
        released_at, start = self.release
        return dict(peak_mps=round(self.peak_mps, 3), sustained_0_5s_mps=round(self.sustained_mps, 3),
                    release_mps=round(math.hypot(start.vx_mps, start.vy_mps), 3),
                    release_to_stop_m=round(math.hypot(pose.x_mm-start.x_mm, pose.y_mm-start.y_mm)/1000, 3),
                    release_to_stop_s=round(tick-released_at, 3))


class ParallelMapper(DualSenseMapper):
    """Left X = common steer angle, right Y = travel speed, right X = in-place spin."""
    def snapshot(self, *, now=None):
        base=super().snapshot(now=now)
        def axis(name):
            raw=self._axes[name];value=max(0.0,(abs(raw)-self.config.stick_deadzone)/(1-self.config.stick_deadzone))
            return response_curve(math.copysign(value,raw),self.config.stick_linear_mix)
        x=axis('left_x');y=axis('right_y');rx=axis('right_x')
        return replace(base,left_x=x,right_x=rx,right_y=y,neutral=base.connected and x==0 and y==0 and rx==0,
                       vx_mps=0.0,vy_mps=0.0,omega_rad_s=0.0)

class PolledReader(DualSenseReader):
    """Fresh samples require a live evdev ioctl, including at neutral."""
    def __init__(self):
        super().__init__(ParallelMapper(ControlConfig(minimum_speed_scale=1.0, max_linear_speed_mps=LINEAR_MAX_MPS, max_angular_speed_rad_s=LINEAR_MAX_MPS/.25)))
        self.generation = 0
    def _initialize_from_device(self, device):
        self.generation += 1
        super()._initialize_from_device(device)
    def _read_device(self, device):
        while not self._stop.is_set():
            ready, _, _ = select.select([device.fd], [], [], .02)
            if ready:
                # ioctl below supplies one atomic application sample; drain events.
                for _ in device.read():
                    pass
            DualSenseReader._initialize_from_device(self, device)
            self._stop.wait(.005)

class Bridge:
    def __init__(self, boot):
        self.lib = ct.CDLL(str(ROOT/'central_firmware/build/canable-rc/libcanable_rc_bridge.so'))
        self.lib.rc_create.argtypes=[ct.c_uint64]; self.lib.rc_create.restype=ct.c_void_p
        self.lib.rc_destroy.argtypes=[ct.c_void_p]; self.lib.rc_rebind.argtypes=[ct.c_void_p]
        self.lib.rc_seed.argtypes=[ct.c_void_p,ct.POINTER(ct.c_float)]
        self.lib.rc_set_module_angles.argtypes=[ct.c_void_p,ct.POINTER(ct.c_float)]
        self.lib.rc_policy.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_uint64,ct.c_uint32,ct.c_uint32,ct.c_uint32,ct.c_uint64,ct.POINTER(ct.c_uint64)]
        self.lib.rc_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_float,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_parallel_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_parallel_yaw_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_float,ct.POINTER(ct.c_float),ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_spin_targets.argtypes=[ct.c_void_p,ct.c_float,ct.POINTER(ct.c_float),ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.context=self.lib.rc_create(boot)
        self.tunable=hasattr(self.lib,'rc_set_tuning')  # older bridges keep compiled limits
        if self.tunable:
            self.lib.rc_set_tuning.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_float];self.lib.rc_set_tuning.restype=ct.c_int
            self.lib.rc_get_tuning.argtypes=[ct.c_void_p,ct.c_uint32];self.lib.rc_get_tuning.restype=ct.c_float
            self.lib.rc_tuning_range.argtypes=[ct.c_uint32,ct.POINTER(ct.c_float)];self.lib.rc_tuning_range.restype=ct.c_int
    def set_tuning(self, ident, value):
        if not self.tunable:raise RuntimeError('C++ bridge lacks rc_set_tuning; rebuild central_firmware/build/canable-rc')
        return bool(self.lib.rc_set_tuning(self.context,ident,value))
    def tuning_snapshot(self, names):
        """{name: effective value} for every bridge tunable, or {} for an older bridge."""
        if not self.tunable:return {}
        return {name:round(self.lib.rc_get_tuning(self.context,ident),6) for name,ident in names.items()}
    def tuning_ranges(self, names):
        out={}
        if not self.tunable:return out
        for name,ident in names.items():
            r=(ct.c_float*2)()
            if self.lib.rc_tuning_range(ident,r):out[name]=(r[0],r[1])
        return out
    def seed(self, angles): self.lib.rc_seed(self.context,(ct.c_float*3)(*angles))
    def set_module_angles(self, angles_deg): self.lib.rc_set_module_angles(self.context,(ct.c_float*3)(*angles_deg))
    def policy(self, now, sequence, age, buttons, health, prepared):
        out=(ct.c_uint64*4)(); self.lib.rc_policy(self.context,now,sequence,age,buttons,health,prepared,out); return list(out)
    def targets(self, twist, feedback, dt):
        out=(ct.c_float*12)()
        if not self.lib.rc_targets(self.context,*twist,(ct.c_float*6)(*feedback),dt,out): raise RuntimeError('IK/trajectory rejected')
        return [list(out)[i*4:i*4+4] for i in range(3)]
    def parallel(self, wheel, angle, track, units, feedback, dt):
        out=(ct.c_float*12)();mask=sum(1<<(u-1) for u in units)
        if not self.lib.rc_parallel_targets(self.context,wheel,angle,int(track),mask,(ct.c_float*6)(*feedback),dt,out):raise RuntimeError('Parallel trajectory rejected')
        return [list(out)[i*4:i*4+4] for i in range(3)]
    def parallel_yaw(self, wheel, angle, yaw_rpm, tangents, track, units, feedback, dt):
        out=(ct.c_float*12)();mask=sum(1<<(u-1) for u in units)
        if not self.lib.rc_parallel_yaw_targets(self.context,wheel,angle,yaw_rpm,(ct.c_float*3)(*tangents),int(track),mask,(ct.c_float*6)(*feedback),dt,out):raise RuntimeError('Parallel yaw trajectory rejected')
        return [list(out)[i*4:i*4+4] for i in range(3)]
    def spin(self, wheel, headings, track, units, feedback, dt):
        out=(ct.c_float*12)();mask=sum(1<<(u-1) for u in units)
        if not self.lib.rc_spin_targets(self.context,wheel,(ct.c_float*3)(*headings),int(track),mask,(ct.c_float*6)(*feedback),dt,out):raise RuntimeError('Spin trajectory rejected')
        return [list(out)[i*4:i*4+4] for i in range(3)]
    def close(self): self.lib.rc_destroy(self.context)

class DriveMode:
    """Right stick Y travels (parallel steer), right stick X spins in place.

    Both live on one physical stick, so the request comes from the dominant
    axis with hysteresis: from parallel, spin is requested once |X| >= ENGAGE
    and |X| >= |Y| (within 45deg of horizontal: a right thumb pushing left
    arcs up-left; dev12 r02 "left does not spin"); from spin, parallel is
    requested only when |Y| >= ENGAGE and |Y| >= LEAVE_DOMINANCE x |X|.
    Small/ambiguous input keeps the mode, left stick X asks for parallel. A
    changed request must persist DWELL_S and every wheel must be below
    SLOW_RPM before the posture changes (dev12 r01: 13 spin sessions <0.4s).
    """
    SLOW_RPM=15.0;ENGAGE=0.3;LEAVE_DOMINANCE=2.0;DWELL_S=0.15
    def __init__(self):self.mode='parallel';self._want=None;self._since=None
    def request(self, left_x, right_x, right_y):
        ax,ay=abs(right_x),abs(right_y)
        if abs(left_x)>=self.ENGAGE:return 'parallel'
        if self.mode=='spin':
            if ay>=self.ENGAGE and ay>=self.LEAVE_DOMINANCE*ax:return 'parallel'
            return 'spin'
        if ax>=self.ENGAGE and ax>=ay:return 'spin'
        return 'parallel'
    def update(self, left_x, right_x, right_y, wheel_speeds, now):
        want=self.request(left_x,right_x,right_y)
        if want==self.mode:self._want=None;self._since=None;return self.mode
        if want!=self._want:self._want=want;self._since=now
        if now-self._since>=self.DWELL_S and all(abs(w)<self.SLOW_RPM for w in wheel_speeds):
            self.mode=want;self._want=None;self._since=None
        return self.mode
    @property
    def pending(self):
        return self._want

def decode_can_health(d):
    """0x2E0+id payload (see firmware/include/control/can_health.h)."""
    f=d[7]
    return dict(central_tec=d[0],central_rec=d[1],c620_tec=d[2],c620_rec=d[3],
                central_busoff=d[4],c620_busoff=d[5],central_tec_max=d[6],
                central_bo=bool(f&1),central_ep=bool(f&2),central_ew=bool(f&4),
                c620_bo=bool(f&8),c620_ep=bool(f&16),c620_ew=bool(f&32),c620_tec_max_ge128=bool(f&64))

def frame(ident, data):
    return can.Message(arbitration_id=ident,is_extended_id=False,is_fd=True,bitrate_switch=True,data=data,check=True)

def next_boot():
    # Persist before CAN use; a backward clock cannot reuse a host boot.
    import fcntl
    path=ROOT/'.local/firmware/config/canable-rc-host-boot';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);old=int(f.read() or 0)
        value=max(old+1,time.time_ns());f.seek(0);f.truncate();f.write(str(value));f.flush()
        import os
        os.fsync(f.fileno())
    return value

def reserve_subscription_counter():
    import fcntl, os
    path=ROOT/'.local/firmware/config/canable-rc-subscription-counter';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);old=int(f.read() or 0)
        start=max(old+1,int(time.time())+100000);limit=start+100000
        if limit>=0xffffffff:raise RuntimeError('Diagnostic counter exhausted; explicit node reset required')
        f.seek(0);f.truncate();f.write(str(limit));f.flush();os.fsync(f.fileno())
    return start,limit

class ApplyWatch:
    """Windowed health instead of per-cycle acknowledgement (dev6 streaming).

    A sequence counts as applied by a unit once its STATE.applied_sequence reaches
    it. Single lost frames are tolerated (node holds the segment end); only when
    some sequence sent >= LIMIT ago is still unapplied by a unit do we stop all.
    The node's own 50ms COMMIT lease stops that unit earlier regardless.
    """
    LIMIT=.150
    def __init__(self):self.sent=[];self.applied={}
    def reset(self):self.sent.clear();self.applied.clear()
    def record_sent(self, sequence, now):
        self.sent.append((now,sequence))
        if len(self.sent)>256:del self.sent[:-256]
    def confirm(self, unit, sequence):
        if sequence>self.applied.get(unit,0):self.applied[unit]=sequence
    def check(self, units, now):
        for at,sequence in self.sent:
            if now-at<self.LIMIT:break
            lagging=[u for u in units if self.applied.get(u,0)<sequence]
            if lagging:raise RuntimeError(f'ID{lagging} applied sequence stalled >= {self.LIMIT*1000:.0f}ms')
        # Everything older than the window has been confirmed; forget it.
        while self.sent and now-self.sent[0][0]>=self.LIMIT and all(self.applied.get(u,0)>=self.sent[0][1] for u in units):
            self.sent.pop(0)

class BufferedSlcanBus(slcanBus):
    """Read USB CDC chunks; retain the existing python-can SLCAN codec."""
    def _read(self, timeout):
        deadline=None if timeout is None else time.monotonic()+timeout
        while True:
            ends=[n for n in (self._buffer.find(b'\r'),self._buffer.find(b'\x07')) if n>=0]
            if ends:
                n=min(ends)+1;line=bytes(self._buffer[:n]);del self._buffer[:n]
                return line.decode('ascii')
            if len(self._buffer)>8192:raise RuntimeError('Invalid SLCAN line length')
            data=self.serialPortOrig.read(max(1,min(8192,self.serialPortOrig.in_waiting)))
            if data:self._buffer.extend(data)
            elif deadline is not None and time.monotonic()>=deadline:return None

class Link:
    central_v2 = False

    def __init__(self, port, units, tag, log, *, central_v2=False, odom_counts=False):
        self.central_v2 = central_v2
        self.hb,self.hb_limit=reserve_subscription_counter()
        self.at=0
        if central_v2:
            self.bus=CentralV2Bus(port,self.hb,odom_counts=odom_counts)
        else:
            timing=can.BitTimingFd.from_sample_point(f_clock=80000000,nom_bitrate=1000000,nom_sample_point=80,data_bitrate=2000000,data_sample_point=75)
            self.bus=BufferedSlcanBus(channel=port,timing=timing,sleep_after_open=.1,timeout=.001)
            self.bus.close();self.bus._write('A0');self.bus._write('M0');self.bus.open()
        self.units=units;self.tag=int(tag,16);self.log=log;self.can_health={};self.motor_currents={}
        self.watch=ApplyWatch();self.session=None;self.states={};self.hello={};self.ready={};self.boots={}
        self.param_acks={}
    def send(self, ident, data):
        self.bus.send(frame(ident,data),timeout=.02)
        self.log.write(json.dumps(dict(t=time.monotonic(),tx_id=hex(ident),data=bytes(data).hex()))+'\n')
    def stop(self):
        for u in self.units:
            try:self.send(0x680+u,b'')
            except Exception:pass
    def poll(self, wait=0, predicate=None):
        until=time.monotonic()+wait
        for _ in range(1000):
            now=time.monotonic()
            if not self.central_v2 and now-self.at>=.05:
                self.hb+=1
                if self.hb>=self.hb_limit:raise RuntimeError('Subscription counter exhausted')
                for u in self.units:self.send(0x6a0+u,b'JG1\x01'+struct.pack('<I',self.hb))
                self.at=now
            m=self.bus.recv(max(0,min(.002,until-now)))
            if m is None:
                if now>=until:return
                continue
            if m.is_error_frame:raise RuntimeError('CAN error frame')
            if m.is_extended_id or m.is_remote_frame or not m.is_fd or not m.bitrate_switch:continue
            d=bytes(m.data);ident=m.arbitration_id
            if ident-0x2b0 in self.units and len(d)==64:
                u=ident-0x2b0;v=STATE.unpack(d)
                if u in self.boots and self.boots[u]!=v[2]:raise RuntimeError(f'ID{u} restarted; restart operator process')
                old=self.states.get(u)
                if old and v[3]<=old[1][3]:continue
                self.boots[u]=v[2];self.states[u]=(now,v)
                if self.session==(v[0],v[1]):self.watch.confirm(u,v[4])
            elif ident-0x400 in self.units and len(d)==32:
                u=ident-0x400;boot,tag,version,caps=struct.unpack_from('<QIII',d)
                if d[20]!=u or any(d[21:24]) or any(d[28:]) or struct.unpack_from('<I',d,24)[0]:continue
                self.hello[u]=(boot,tag,version,caps)
            elif ident-0x420 in self.units and len(d)==48 and not any(d[40:]):
                v=struct.unpack_from('<QQQIIII',d);u=ident-0x420
                self.ready[u]=(now,v)
                if v[2]==self.boots.get(u) and self.session==(v[0],v[1]):self.watch.confirm(u,v[6])
            elif ident-0x2d0 in self.units and len(d)==64:
                # Preserve raw DIAG (mode current commands, motor feedback and
                # validity) for load analysis; it does not establish health or
                # acknowledge a trajectory.
                self.motor_currents[ident-0x2d0] = (now, struct.unpack_from('<hh', d, 36))
            elif ident-tuning.PARAM_ACK_ID in self.units and len(d)==32:
                # Drive PARAM answer (runtime tuning); consumed by tuning.apply_drive.
                ack=tuning.parse_param_ack(d)
                if ack is None:continue
                self.param_acks[ident-tuning.PARAM_ACK_ID]=ack
            elif ident-0x2e0 in self.units and len(d)==8:
                # CAN health (dev13+): TEC/REC, bus-off counts, error flags per bus.
                # Logged and kept for display only; never establishes health.
                self.can_health[ident-0x2e0]=(now,decode_can_health(d))
            else:continue
            self.log.write(json.dumps(dict(t=now,id=hex(ident),data=d.hex()))+'\n')
            if predicate is not None and predicate():return
            if now>=until:return
        raise RuntimeError('CAN receive backlog')
    def healthy(self):
        now=time.monotonic()
        for u in self.units:
            if u not in self.states or u not in self.hello:return False
            at,v=self.states[u];h=self.hello[u]
            if now-at>=.10 or h!=(v[2],self.tag,2,1) or v[13] or v[12]&31!=31 or not v[11]&32:return False
        return True
    def ack(self, u, boot, epoch):
        r=self.ready.get(u)
        if not r or time.monotonic()-r[0]>=.35:return None  # READY is 10Hz + on change
        v=r[1]
        return v if v[:3]==(boot,epoch,self.boots.get(u)) and v[3]==epoch else None
    def prepare(self, boot, epoch, seconds=.15):
        """PREPARE all units; resend IDENTICAL bytes every 40ms to units not yet
        prepared, within one fixed deadline (node never extends on duplicates)."""
        packets={u:struct.pack('<QQQII',boot,epoch,self.boots[u],epoch,0) for u in self.units}
        done=lambda u:(r:=self.ack(u,boot,epoch)) and r[4]&1
        end=time.monotonic()+seconds
        while True:
            for u in self.units:
                if not done(u):self.send(0x410+u,packets[u])
            resend=min(end,time.monotonic()+.04)
            while time.monotonic()<resend:
                self.poll(.002,lambda:all(done(u) for u in self.units))
                if all(done(u) for u in self.units):return
            if time.monotonic()>=end:raise RuntimeError('PREPARE not acknowledged')
    def wait(self, predicate, seconds=.035):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.poll(.001,predicate)
            if predicate():return
        raise RuntimeError('Node acknowledgement timeout')
    def cycle(self, boot, epoch, sequence, targets):
        """Fire-and-forget: 3 TRAJECTORY then COMMIT, back to back, no waiting.

        The PC is not a real-time master (USB-SLCAN round trip p50 6ms / max
        15.6ms measured), so per-cycle acknowledgement is not required. A unit
        that misses its TRAJECTORY ignores the COMMIT and holds; the next cycle
        supersedes it. Progress is judged over a window by ApplyWatch.
        """
        if self.session!=(boot,epoch):self.session=(boot,epoch);self.watch.reset()
        packets=[]
        for u in self.units:
            a,rate,accel,wheel=targets[u-1]
            if not all(math.isfinite(x) for x in (a,rate,accel,wheel)):raise RuntimeError('Nonfinite target')
            values=[round(x*1000) for x in (a,rate,accel,wheel)]
            packets.append((0x230+u,struct.pack('<QQIIiiiiiI',boot,epoch,sequence,20000,*values,0,0)))
        packets.append((0x021,struct.pack('<QQII',boot,epoch,sequence,int(time.monotonic()*1e6)&0xffffffff)))
        if self.central_v2:
            self.bus.cycle(packets)
            sent=time.monotonic()
            for ident,data in packets:
                self.log.write(json.dumps(dict(t=sent,tx_id=hex(ident),data=data.hex()))+"\n")
        else:
            for ident,data in packets:self.send(ident,data)
        now=time.monotonic();self.watch.record_sent(sequence,now);self.watch.check(self.units,now)

def front_posture(data):
    """Schema3: ID3 jig zero faces body forward; jig zero is radial at 120deg.

    Returns (front_local_deg, wheel_sign) per unit 1..3. Body angle theta maps to
    local = front_local + theta (CCW positive for body and every unit), and wire
    wheel rpm = wheel_sign * body wheel rpm. ID1/ID2 reach the parallel forward
    posture through the 180deg-equivalent angle, so their wheel sign is -1.
    The posture is fixed per unit; there is no dynamic 180deg flip.
    """
    if data.get('schema_version')!=3 or data.get('model')!='radial_jig_zero_front_posture':
        raise RuntimeError('Schema3 front posture required; ID2-forward schema2 and hand offsets are rejected')
    if data.get('reference_unit')!=3:raise RuntimeError('Expected ID3 jig zero facing body forward')
    front=[];sign=[]
    for u in (1,2,3):
        f=data['front_local_deg'][str(u)];w=data['front_wheel_sign'][str(u)]
        if isinstance(f,bool) or not isinstance(f,(int,float)) or not math.isfinite(f) or abs(f)>180:raise RuntimeError('Invalid front_local_deg')
        if w not in (-1,1):raise RuntimeError('front_wheel_sign must be +1/-1')
        front.append(float(f));sign.append(int(w))
    if abs(front[2])>1e-6 or sign[2]!=1:raise RuntimeError('ID3 must define body forward with +1 wheel sign')
    # Heading driven by +rpm at jig zero must be radial, 120deg apart.
    heading=sorted(((-front[i]+(0 if sign[i]>0 else 180))%360) for i in range(3))
    if any(abs(a-b)>1e-6 for a,b in zip(heading,[0,120,240])):raise RuntimeError('Front posture is not consistent with 120deg radial jig zero')
    # Measured per-unit drive polarity (hardware fact, e.g. motor placement or
    # mirrored bevel). The posture check above assumes identical modules; a unit
    # whose +wheel rpm physically turns the other way is corrected here, on both
    # command and measurement, without weakening that check. 2026-11-16: ID2=-1
    # (user observed only ID2 rolling backward on a forward command).
    polarity=data.get('drive_polarity',{'1':1,'2':1,'3':1})
    for u in (1,2,3):
        v=polarity.get(str(u),1)
        if isinstance(v,bool) or v not in (-1,1):raise RuntimeError('drive_polarity must be +1/-1')
        sign[u-1]*=int(v)
    return front,sign

def spin_reference_rpm(right_x, wheel_limit_rpm, *, central_v2=False):
    # Ground tests showed positive model RPM turns this Central V2 robot clockwise.
    return (right_x if central_v2 else -right_x) * wheel_limit_rpm


def manual_spin_limit_rpm(wheel_limit_rpm):
    return min(90.0, wheel_limit_rpm)


def spin_headings(data):
    """Body-frame CCW tangent heading per unit for in-place rotation.

    Module position angle = heading of +rpm at jig zero under the schema3
    radial model (posture sign, before measured drive polarity); tangent =
    position + 90deg. If the radial premise were inward rather than outward,
    every heading shifts by 180deg: the robot just spins the other way, the
    units never fight.
    """
    front, _ = front_posture(data)
    return _spin_headings(front, data)


def _spin_headings(front, data):
    return [(-angle + (0 if data['front_wheel_sign'][str(unit)] > 0 else 180) + 90.0) % 360
            for unit, angle in enumerate(front, 1)]


def module_position_angles(headings, yaw_sign):
    """Body-frame polar position angle (deg) of each module consistent with
    spin_headings and odom yaw_sign (+1: outward radial, -1: inward radial)."""
    shift = -90.0 if (yaw_sign is None or yaw_sign > 0) else 90.0
    return [(float(h) + shift) % 360.0 for h in headings]

def load_alignment(path, units):
    if any(u not in (1,2,3) for u in units):raise RuntimeError('Invalid module ID')
    return front_posture(json.loads(Path(path).read_text()))


def check_auto_controller(snapshot, generation, initial_generation):
    if snapshot.circle:
        raise RuntimeError('DualSense Circle pressed')
    if (not snapshot.connected or generation != initial_generation or
            snapshot.sample_age_ms is None or snapshot.sample_age_ms >= 100):
        raise RuntimeError('DualSense connection or fresh input lost')
    if not snapshot.neutral or snapshot.deadman or snapshot.options:
        raise RuntimeError('DualSense moved during automatic trial')


class AutomaticSpinInput:
    def __init__(self):
        self.options_sent = False
        self.trial_at = None

    def update(self, snapshot, tick, *, ready, armed, phase, cut, rotating):
        if not self.options_sent and ready:
            self.options_sent = True
            return replace(snapshot, options=True)
        if cut or phase == 'done' or not armed:
            self.trial_at = None
            return snapshot
        if self.trial_at is None:
            self.trial_at = tick
        elapsed = tick - self.trial_at
        if not rotating and elapsed >= 4:
            raise RuntimeError(f'Trial {phase}: no expected rotation within 4 seconds')
        if elapsed < .15:
            return replace(snapshot, deadman=True)
        return replace(snapshot, deadman=True, right_x=-1.0, neutral=False)


def log_hold_target(hold_last, hold_target, course, pose, hold_pose=None):
    if hold_target is None:
        return
    if course is None:
        hold_last.update(pose_fb_yaw_deg=hold_target)
    else:
        hold_last.update(course_yaw_deg=hold_target,
                         course_pose_yaw_deg=(hold_pose or pose).yaw_deg,
                         course_yaw_bias_deg=course.yaw_bias_deg,
                         course_lateral_m=course.offset(pose)[1],
                         course_wall_scan_t=course.scan_at,
                         course_wall_receive_skew_s=getattr(course, 'wall_receive_skew_s', None))


def main(argv=None, *, preflight_profile=None):
    """Run the RC session, or validate a launcher profile without opening hardware."""
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--central-v2',action='store_true',help='Use Central V2 USB float-test bridge; yaw correction is logged only')
    p.add_argument('--central-v2-manual',action='store_true',help='Supervised DualSense driving until Circle, E-stop or input loss')
    p.add_argument('--manual-top-speed',action='store_true',help='Measure one forward pull and stop after R1 release')
    p.add_argument('--grounded-profile',action='store_true',help='Run --float-profile on the floor: straight drive only, planned travel <= plan max_travel_m (default 0.40, max 2.0) m, stop beyond it +0.10 m / 10 deg / 3x cap speed')
    p.add_argument('--float-profile',help='Wheels-off-the-ground bench: after the operator arms with Options, synthesize R1/sticks from "default" or a plan JSON (tools/linux/float_profile.py); manual mode, cap <= 40 rpm')
    p.add_argument('--pose-fb',choices=('plan','off','shadow','on'),default='plan',
                   help='Plan-path feedback for --float-profile (tools/linux/pose_feedback.py): plan = the plan\'s '
                        '"pose_feedback" mode (default off); shadow logs corrections without applying them')
    p.add_argument('--manual-heading-profile',choices=('pi','rate-ff'),default='pi',
                   help='Manual straight-travel heading controller (default: pi)')
    p.add_argument('--central-v2-spin-ab',nargs='?',const='A',choices=('A','B'),help='Compare left spins with and without correction, or resume trial B')
    p.add_argument('--central-v2-spin-auto',action='store_true',help='Run both left-spin trials automatically; DualSense Circle cuts the test')
    p.add_argument('--auto-plan',help='Automatic straight round trips from a plan JSON (tools/linux/auto_straight.py); the human presses Options to energize and supervises with Circle / E-stop')
    p.add_argument('--auto-stop-after-out', action='store_true',
                   help='Stop and disable drive at the end of one outbound leg for stationary measurement')
    p.add_argument('--auto-position-right',action='store_true',help='Run a single supervised rightward positioning move')
    p.add_argument('--auto-return-log', help='Return to the original ODOM pose recorded in this automatic trial log')
    p.add_argument('--auto-return-offset-m', type=float, default=0.0,
                   help='Shift the saved return origin sideways in its own frame (+ = left, - = right), |offset| <= 0.30 m')
    p.add_argument('--auto-align-only', action='store_true',
                   help='Stop and disable drive after the right-wall and forward-steering setup')
    p.add_argument('--auto-right-wall', type=float, metavar='ROTATION_CLEAR_M',
                   help='Align to the right wall before each trial; measured swept radius plus margin from the LiDAR, in m')
    p.add_argument('--right-wall-align-deg', type=float, default=0.6,
                   help='Accepted right-wall alignment error in degrees (0.3–1.0)')
    p.add_argument('--right-wall-target-normal-deg', type=float,
                   help='Surveyed right-wall normal for --auto-align-only (default -90 degrees)')
    p.add_argument('--align-start-log', help='Saved course origin for lateral alignment before --auto-align-only ends')
    p.add_argument('--right-wall-target-distance-m', type=float,
                   help='Surveyed right-wall distance at the saved origin, used with --align-start-log')
    p.add_argument('--right-wall-restore-m', type=float, default=0.05,
                   help='Approach from the initial right-wall distance that triggers a left retreat (m)')
    p.add_argument('--guard-udp',type=int,help='UDP port of lidar_wall_capture.py --guard-udp (required with --auto-plan)')
    p.add_argument('--wall-approach-m', type=float, default=0.10,
                   help='Stop when the reference wall gets this much closer than at the trial start (0.05-0.30 m)')
    p.add_argument('--auto-leg-timeout-margin-s', type=float, default=3.0,
                   help='Additional time above nominal leg duration (3–6 seconds)')
    p.add_argument('--front-stop-m',type=float,help='stop when the LiDAR corridor return ahead is nearer than this (laser to robot front + margin; required with --auto-plan)')
    p.add_argument('--central-v2-straight-leg',choices=('forward','reverse','roundtrip'),help='Straight drive with heading hold; Options enables power and Circle cuts power')
    p.add_argument('--central-v2-spin-feedback',action='store_true',help='Enable bounded low-speed spin rate feedback on Central V2')
    p.add_argument('--central-v2-wheel-rpm',type=float,default=20.0,help='Wheel cap for the Central V2 bench (40 rpm for bench modes, up to 100 for automatic straight trials or 1200 for manual RC with matching relay)')
    p.add_argument('--port');p.add_argument('--units',nargs='+',type=int,choices=(1,2,3),default=[3]);p.add_argument('--tag',required=True)
    p.add_argument('--run',action='store_true');p.add_argument('--external-power-bench',action='store_true')
    p.add_argument('--seconds',type=float,default=0);p.add_argument('--output',required=True)
    p.add_argument('--timing-output',help='Optional timing JSON saved after CAN shutdown; never overwritten')
    p.add_argument('--alignment',default=str(ROOT/'.local/firmware/config/canable-rc-alignment.json'))
    p.add_argument('--odom-feedback',action='store_true',help='Use F405 gyro-fused pose via Central V2 USB for heading hold / spin rate (falls back to open loop when stale)')
    p.add_argument('--odom-port',help='Central V2 monitor serial port (default: /dev/serial/by-id/*Central_V2*)')
    p.add_argument('--odom-counts', action='store_true',
                   help='Log F405 J4/J5/J6 counts alongside pose (requires Central V2 both-raw support)')
    p.add_argument('--odom-yaw-sign',type=int,choices=(1,-1),help='Spin-model to body yaw sign already verified on this robot; otherwise confirmed by the first spin')
    p.add_argument('--odom-monitor-udp', type=int, metavar='PORT',
                   help='Mirror Central V2 ODOM_STATE to a loopback ROS monitor without waiting')
    p.add_argument('--profile', help='Test profile JSON (tools/linux/tuning.py, docs/software/TEST_PROFILES.md): '
                   'runner constants, C++ bridge limits, drive RAM overrides and heading-hold gains')
    preflight = preflight_profile is not None
    if preflight:
        actions = {action.dest: action for action in p._actions if action.dest != 'help'}
        for key, value in preflight_profile.get('args', {}).items():
            action = actions.get(key)
            if action is None:
                p.error(f'unknown runner option args.{key}')
            if value is None:
                continue
            if type(value) is bool and action.nargs not in (0, '?'):
                p.error(f'args.{key} requires a value')
            if (isinstance(value, list) and action.nargs not in ('+', '*')
                    or action.nargs == 0 and type(value) is not bool):
                p.error(f'invalid value for args.{key}')
            values = value if isinstance(value, list) else [value]
            if any(isinstance(item, str) and (item.startswith('--') or item == '-h') for item in values):
                p.error(f'args.{key} contains a runner option as a value')
    a=p.parse_args(argv)
    if preflight and (len(a.tag) != 8 or any(c not in '0123456789abcdefABCDEF' for c in a.tag)):
        p.error('--tag must be 8 hexadecimal digits')
    for name, value in vars(a).items():
        if isinstance(value, float) and not math.isfinite(value):
            p.error(f'--{name.replace("_", "-")} must be finite')
    if a.guard_udp is not None and not 1 <= a.guard_udp <= 65535:
        p.error('--guard-udp requires a valid UDP port')
    profile=preflight_profile;runner_changes={}
    if a.profile and not preflight:
        try:
            profile=tuning.load(a.profile)
        except tuning.ProfileError as exc:
            p.error(f'--profile: {exc}')
        if profile.get('drive_tag') and profile['drive_tag']!=a.tag.lower():
            p.error(f'--profile is for drive tag {profile["drive_tag"]}, not {a.tag}')
        runner_changes=tuning.apply_runner(profile,{'canable_rc':sys.modules[__name__],'float_profile':sys.modules['float_profile']})
    if preflight:
        # The launcher runs the live runner from ROOT, regardless of its own cwd.
        for dest in ('auto_plan', 'auto_return_log', 'align_start_log', 'timing_output'):
            if getattr(a, dest):
                setattr(a, dest, ROOT / getattr(a, dest))
        if a.float_profile and a.float_profile != 'default':
            a.float_profile = str(ROOT / a.float_profile)
    if a.odom_counts and not a.central_v2:
        p.error('--odom-counts requires --central-v2')
    if a.odom_monitor_udp is not None and (not a.central_v2 or not 1 <= a.odom_monitor_udp <= 65535):
        p.error('--odom-monitor-udp requires --central-v2 and a valid UDP port')
    auto = AutomaticSpinInput() if a.central_v2_spin_auto else None
    if a.auto_position_right and (not a.auto_plan or a.central_v2_wheel_rpm > 10
                                  or a.front_stop_m is None or a.front_stop_m < .35):
        p.error('--auto-position-right requires --auto-plan, a wheel cap of 10 rpm or less, and a stop distance of at least 0.35 m')
    if a.auto_align_only and (a.auto_right_wall is None or a.auto_stop_after_out):
        p.error('--auto-align-only requires --auto-right-wall without an outbound maneuver')
    if a.right_wall_target_normal_deg is not None and (
            not a.auto_align_only or not -105 <= a.right_wall_target_normal_deg <= -75):
        p.error('--right-wall-target-normal-deg requires --auto-align-only and a value in [-105, -75]')
    if a.align_start_log or a.right_wall_target_distance_m is not None:
        if (not a.align_start_log or not a.auto_align_only or a.right_wall_target_distance_m is None
                or not .3 <= a.right_wall_target_distance_m <= 6):
            p.error('--align-start-log requires --auto-align-only and --right-wall-target-distance-m in [0.3, 6]')
    if a.auto_stop_after_out and (not a.auto_plan or a.auto_position_right
                                  or a.auto_return_log or a.auto_right_wall is not None):
        p.error('--auto-stop-after-out requires a straight plan without another maneuver')
    if a.auto_return_log and (not a.auto_plan or a.auto_position_right or a.auto_right_wall is not None
                              or not 5 <= a.central_v2_wheel_rpm <= RETURN_MAX_RPM):
        p.error(f'--auto-return-log requires --auto-plan, 5–{RETURN_MAX_RPM:g} rpm, and no other automatic maneuver')
    if a.auto_right_wall is not None and (
            not a.auto_plan or a.auto_position_right or not 5 <= a.central_v2_wheel_rpm <= 10
            or not 0.30 <= a.auto_right_wall <= 2 or not 0.02 <= a.right_wall_restore_m <= 0.08
            or not 0.3 <= a.right_wall_align_deg <= 1.0):
        p.error('--auto-right-wall requires --auto-plan, rotation clearance 0.30–2 m, '
                'wheel cap 5–10 rpm, restore threshold 0.02–0.08 m and alignment tolerance 0.3–1.0°')
    if not .05 <= a.wall_approach_m <= .30:
        p.error('--wall-approach-m must be in [0.05, 0.30]')
    if not 3 <= a.auto_leg_timeout_margin_s <= 6:
        p.error('--auto-leg-timeout-margin-s must be in [3, 6]')
    if a.auto_plan:
        if a.central_v2_straight_leg not in (None,'roundtrip'):p.error('--auto-plan uses the roundtrip straight mode')
        a.central_v2_straight_leg='roundtrip'
        if a.guard_udp is None or a.front_stop_m is None:p.error('--auto-plan requires --guard-udp and --front-stop-m')
        if not .2<=a.front_stop_m<=2.0:p.error('--front-stop-m must be in [0.2, 2.0]')
    straight = a.central_v2_straight_leg
    roundtrip = straight == 'roundtrip'
    manual = a.central_v2_manual
    operator_session = bool(straight or manual)
    if a.manual_top_speed and not manual:
        p.error('--manual-top-speed requires --central-v2-manual')
    if a.manual_heading_profile != 'pi' and not manual:
        p.error('--manual-heading-profile requires --central-v2-manual')
    if manual and (not a.central_v2 or not a.run or a.odom_yaw_sign != -1 or
                   straight or a.central_v2_spin_ab or auto):
        p.error('--central-v2-manual requires --central-v2 --run --odom-yaw-sign -1 without automatic modes')
    if straight and (not a.central_v2 or not a.run or a.odom_yaw_sign != -1 or
                     a.central_v2_spin_ab or a.central_v2_spin_feedback or auto):
        p.error('--central-v2-straight-leg requires --central-v2 --run --odom-yaw-sign -1 without spin modes')
    if auto:
        if a.central_v2_spin_ab is not None or a.timing_output or a.central_v2_wheel_rpm != 15:
            p.error('--central-v2-spin-auto runs both trials at --central-v2-wheel-rpm 15 without timing instrumentation')
        a.central_v2_spin_ab = 'A'
    if a.central_v2_spin_ab: a.central_v2_spin_feedback=True
    if a.timing_output and Path(a.timing_output).exists():p.error('Timing output already exists')
    if a.timing_output and Path(a.timing_output).resolve()==Path(a.output).resolve():p.error('Timing and CAN outputs must differ')
    if a.run and not (a.external_power_bench or a.central_v2):p.error('--run requires --external-power-bench or --central-v2')
    if a.central_v2 and (a.external_power_bench or a.odom_port):
        p.error('--central-v2 uses one USB connection and its own power control')
    if a.central_v2_spin_feedback and not (a.central_v2 and a.run and a.odom_yaw_sign == -1):
        p.error('--central-v2-spin-feedback requires --central-v2 --run --odom-yaw-sign -1')
    straight_plan = (a.auto_plan and not a.auto_position_right and not a.auto_return_log
                     and a.auto_right_wall is None)
    wheel_cap_max = 1200 if manual else (200 if straight_plan else 40)
    if not 0 < a.central_v2_wheel_rpm <= wheel_cap_max:
        p.error(f'--central-v2-wheel-rpm must be in (0, {wheel_cap_max}]')
    high_speed_manual = manual and a.central_v2_wheel_rpm > 40
    extended_straight = bool(straight_plan) and a.central_v2_wheel_rpm > 40
    fast_return = a.auto_return_log is not None and a.central_v2_wheel_rpm > RETURN_APPROACH_RPM
    manual_ramp = ManualWheelRamp() if manual and not (a.manual_top_speed or a.float_profile) else None
    travel_ramp = StraightTravelRamp() if manual and not manual_ramp and a.central_v2_wheel_rpm >= 600 else None
    top_speed = TopSpeedRun() if a.manual_top_speed else None
    initial_steering = StartSteeringAlignment() if manual else None
    float_profile = None
    if a.grounded_profile and not a.float_profile:
        p.error('--grounded-profile requires --float-profile')
    if a.float_profile:
        # Floated bench stays <= 40 rpm; grounded sweeps are raised in stages with the user (2026-12-02: 60, 80, then 100).
        cap_limit = GROUNDED_PROFILE_MAX_RPM if a.grounded_profile else 40
        if not manual or top_speed or a.central_v2_wheel_rpm > cap_limit:
            p.error(f'--float-profile requires --central-v2-manual without --manual-top-speed and a wheel cap <= {cap_limit} rpm')
        try:
            float_profile = FloatProfile(
                load_profile(a.float_profile, a.central_v2_wheel_rpm, a.grounded_profile),
                a.central_v2_wheel_rpm,
                grounded=a.grounded_profile,
                trajectory_follower=load_trajectory_follower(a.float_profile, a.pose_fb),
            )
            if float_profile.trajectory_follower is None:
                float_profile.pose_fb = load_pose_feedback(a.float_profile, float_profile.steps, a.pose_fb)
        except (OSError, ValueError) as exc:
            p.error(f'--float-profile: {exc}')
    if a.pose_fb != 'plan' and not a.float_profile:
        p.error('--pose-fb requires --float-profile')
    if (roundtrip or manual) and a.seconds != 0:
        p.error('Operator-controlled power sessions omit --seconds')
    if a.central_v2 and a.run and not (roundtrip or manual) and not 0 < a.seconds <= 20:
        p.error('Central V2 powered float test requires --seconds in (0, 20]')
    if len(a.units)!=len(set(a.units)):p.error('Duplicate unit')
    if a.central_v2 and a.run and a.units != [1,2,3]:p.error('Central V2 float test requires --units 1 2 3')
    path=Path(a.output)
    if path.suffix=='.zst' and not logio.available():
        p.error('--output *.zst needs the zstandard package (.venv/bin/pip install zstandard)')
    if logio.exists(path.with_suffix('') if path.suffix in logio.COMPRESSED else path):
        p.error(f'{path}: a log for this run already exists')
    drive_mode=DriveMode()
    feed=None;yawfb=None;odom_events=set()
    if a.odom_feedback and not a.central_v2:
        yawfb=YawFeedback(a.odom_yaw_sign)
    if a.central_v2:
        yawfb=YawFeedback(a.odom_yaw_sign if a.central_v2_spin_feedback or operator_session else None,
                          low_speed_spin=a.central_v2_spin_feedback, low_speed_hold=operator_session)
        if manual and a.manual_heading_profile == 'rate-ff':
            yawfb.set_hold_ext(rate_kr=1.5, ff_learn_per_s=0.5, ff_init=0.0)
    auto_straight=None;guard_sock=None;guard_latest=[None]
    if a.auto_plan:
        limits=Limits(front_stop_m=a.front_stop_m,max_rpm=a.central_v2_wheel_rpm,wall_approach_m=a.wall_approach_m,
                      leg_timeout_margin_s=a.auto_leg_timeout_margin_s,
                      right_wall_rotation_clear_m=a.auto_right_wall,
                      right_wall_restore_m=a.right_wall_restore_m,
                      right_wall_align_deg=a.right_wall_align_deg,
                      right_wall_target_normal_deg=(-90.0 if a.right_wall_target_normal_deg is None
                                                    else a.right_wall_target_normal_deg),
                      right_wall_target_distance_m=a.right_wall_target_distance_m)
        if a.auto_position_right:
            limits.min_leg_m = .03       # LiDAR-measured sideways correction, 3-20 cm (ODOM is exact for slow moves)
            limits.overrun_m = .025
        plan = load_plan(a.auto_plan, limits)
        if a.central_v2_wheel_rpm > 100 and not (
                straight_plan and all(trial.get('soft_start_stop') is True and trial.get('wheel_rpm', 0) >= 100
                                      for trial in plan['trials'])):
            p.error('above 100 rpm requires the soft start and stop straight plan')
        ground_steer = plan.get('mode') == 'ground_steer'
        if ground_steer and (a.auto_position_right or a.auto_return_log or a.auto_right_wall or a.auto_stop_after_out):
            p.error('ground steering cannot be combined with a travel maneuver')
        if any('right_wall_profile_m' in trial for trial in plan['trials']) and (
                a.auto_return_log or a.auto_position_right):
            p.error('right-wall profile is for straight trials only')
        if plan.get('return_realign') and a.auto_stop_after_out:
            p.error('return_realign requires a round trip')
        if (a.auto_stop_after_out or a.auto_align_only) and len(plan['trials']) != 1:
            p.error('single-maneuver setup requires a single trial')
        if a.auto_position_right and (len(plan['trials']) != 1 or not .03 <= plan['trials'][0]['leg_m'] <= .20):
            p.error('--auto-position-right requires exactly one move of 0.03-0.20 m')
        if a.auto_return_log:
            reference = load_reference(a.auto_return_log)
            if not abs(a.auto_return_offset_m) <= .30:
                p.error('--auto-return-offset-m must be within ±0.30 m')
            if a.auto_return_offset_m:
                if reference.wall_normal_deg is not None:
                    p.error('--auto-return-offset-m is only for ODOM-only returns')
                heading = math.radians(reference.yaw_deg)
                reference = dataclasses.replace(reference,
                                                x_m=reference.x_m - math.sin(heading) * a.auto_return_offset_m,
                                                y_m=reference.y_m + math.cos(heading) * a.auto_return_offset_m)
            if len(plan['trials']) != 1:
                p.error('--auto-return-log requires a single trial')
            auto_straight = AutoReturn(plan, limits, reference, lambda *_a, **_k: None, set_hold=yawfb.set_hold)
        elif ground_steer:
            auto_straight = GroundSteer(plan, limits)
        else:
            auto_straight=AutoStraight(plan,limits,yawfb.set_hold,lambda *_a,**_k:None,set_hold_ext=yawfb.set_hold_ext,
                                      position_right=a.auto_position_right, outbound_only=a.auto_stop_after_out,
                                      prepare_forward=not a.auto_position_right, alignment_only=a.auto_align_only,
                                      start_reference=load_reference(a.align_start_log) if a.align_start_log else None)
    def lidar_guard():
        while guard_sock is not None:
            try:guard_latest[0]=json.loads(guard_sock.recv(4096))
            except BlockingIOError:break
        return guard_latest[0]
    boot=1 if preflight else next_boot();bridge=Bridge(boot)
    try:
        if profile:tuning.validate(profile,bridge.tuning_ranges(tuning.BRIDGE))
        bridge_tuning=tuning.apply_bridge(profile or {},bridge)
        hold_tuning=tuning.apply_heading_hold(profile or {},yawfb) if yawfb else {}
        if profile and not yawfb and (profile.get('heading_hold') or profile.get('heading_hold_ext')):
            raise tuning.ProfileError('heading_hold needs a Central V2 session with yaw feedback')
    except (tuning.ProfileError,RuntimeError,ValueError) as exc:
        bridge.close()
        if yawfb:
            yawfb.close()
        p.error(f'--profile: {exc}')
    if preflight:
        bridge.close()
        if yawfb:
            yawfb.close()
        return 0

    port=a.port or str(next(Path('/dev/serial/by-id').glob('*Central_V2*' if a.central_v2 else '*CANable*')))
    path.parent.mkdir(parents=True,exist_ok=True)
    if a.timing_output:Path(a.timing_output).parent.mkdir(parents=True,exist_ok=True)
    offsets, wheel_sign, headings = [0.0]*3, [1]*3, [90.0]*3
    if a.run:
        alignment = json.loads(Path(a.alignment).read_text())
        offsets, wheel_sign = front_posture(alignment)
        headings = _spin_headings(offsets, alignment)
        bridge.set_module_angles(module_position_angles(headings, a.odom_yaw_sign))
    if a.odom_feedback and not a.central_v2:
        feed=OdomFeed(a.odom_port or str(next(Path('/dev/serial/by-id').glob('*Central_V2*'))))
    if a.auto_plan:
        guard_sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);guard_sock.bind(('127.0.0.1',a.guard_udp));guard_sock.setblocking(False)
    reader=PolledReader()
    limiter = HighSpeedLimiter(a.central_v2_wheel_rpm) if high_speed_manual else SpeedLimiter(initial_percent=50 if manual else 20)
    trace=TimingTrace() if a.timing_output else None
    console=AsyncWriter(sys.stdout,flush_each=True)
    def emit_line(text,flush=True):console.write(text+'\n')
    emit=trace.wrap('status_print',emit_line) if trace else emit_line
    sleep=trace.wrap('loop_sleep',time.sleep) if trace else time.sleep
    if trace:
        reader.snapshot=trace.wrap('input_snapshot',reader.snapshot)
        bridge.policy=trace.wrap('input_policy',bridge.policy)
        bridge.parallel=trace.wrap('trajectory_compute',bridge.parallel)
    targets=[[0.0]*4 for _ in range(3)]
    if feed:feed.start()
    reader.start();started=time.monotonic();generation=0;sample=0;epoch=0;seq=0;prepared=0;armed=False;was_active=False;last_print=0;last_step=started;stopped_since=None;steering_started=False
    try:
        monitor_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if a.odom_monitor_udp else nullcontext()
        with logio.open_writer(path) as log_file, monitor_socket as odom_monitor:
            log=writer=AsyncWriter(log_file)
            # Every decoded ODOM record (pose/counts/quality...) for offline localization analysis
            # (tools/linux/odom_leg_analysis.py). AsyncWriter is a thread-safe queue.
            if feed:feed.on_record=lambda r:writer.write(json.dumps(dict(odom_rec=r))+"\n")
            if trace:log=TimedLog(log,trace)
            link=Link(port,a.units,a.tag,log,central_v2=a.central_v2,odom_counts=a.odom_counts)
            if a.central_v2:
                feed=link.bus
                if odom_monitor is not None:
                    odom_monitor.setblocking(False)
                dropped_mirror = 0
                def record_odom(record):
                    nonlocal dropped_mirror
                    envelope = dict(odom_rec=record)
                    if odom_monitor is not None and record['id'] == '0x304':
                        packet = json.dumps(dict(**envelope, received_ns=time.time_ns())).encode()
                        try:
                            odom_monitor.sendto(packet, ('127.0.0.1', a.odom_monitor_udp))
                        except OSError:
                            dropped_mirror += 1
                    writer.write(json.dumps(envelope) + "\n")
                feed.on_record = record_odom
            if trace:trace.instrument_link(link)
            def test_event(event, **fields):
                line = json.dumps(dict(event=event, t=time.monotonic(), **fields))
                log.write(line + '\n')
                emit(line)
            if float_profile:
                float_profile.event = test_event
                fb_summary = (
                    float_profile.trajectory_follower.summary()
                    if float_profile.trajectory_follower is not None
                    else float_profile.pose_fb.summary()
                )
                trace_event = 'trajectory_fb' if float_profile.trajectory_follower is not None else 'pose_fb'
                test_event('float_profile', spec=a.float_profile, steps=float_profile.steps,
                           wheel_cap_rpm=a.central_v2_wheel_rpm, pose_fb=fb_summary)
                float_profile.trace = lambda **fields: log.write(
                    json.dumps(dict(event=trace_event, t=time.monotonic(), **fields)) + '\n')
            if auto_straight:
                auto_straight.event=test_event
                test_event('auto_plan', path=a.auto_plan, plan=auto_straight.plan, front_stop_m=a.front_stop_m,
                           guard_udp=a.guard_udp, control_sha256=controller_fingerprint(), drive_tag=a.tag,
                           wheel_cap_rpm=a.central_v2_wheel_rpm, leg_timeout_margin_s=a.auto_leg_timeout_margin_s, wall_approach_m=a.wall_approach_m,
                           outbound_only=a.auto_stop_after_out, alignment_only=a.auto_align_only,
                           right_wall_target_normal_deg=a.right_wall_target_normal_deg,
                           align_start_log=a.align_start_log, right_wall_target_distance_m=a.right_wall_target_distance_m)
            auto_test_fault = False
            try:
                drive_tuning={}
                if a.run:
                    # Always resynchronise drive RAM overrides: a profile-less run clears any
                    # left by an earlier session, so an old setting never carries over.
                    settle=time.monotonic()+1.0
                    while time.monotonic()<settle and not all(u in link.boots for u in a.units):link.poll(.01)
                    try:
                        drive_tuning=tuning.apply_drive(link,a.units,profile or {})
                    except tuning.DriveParamError as exc:
                        raise RuntimeError(str(exc)) from exc
                test_event('test_profile',name=profile and profile['name'],path=a.profile,
                           sha256=profile and tuning.sha256(profile),profile=profile,runner=runner_changes,
                           bridge=bridge_tuning,heading_hold=hold_tuning,drive=drive_tuning,
                           drive_expected_digest=f'{tuning.drive_digest(tuning.drive_overrides(profile or {})):08x}')
                if operator_session:
                    deadline = time.monotonic() + 5
                    stationary_at = None
                    while time.monotonic() < deadline:
                        link.poll(.005)
                        tick = time.monotonic()
                        if reader.snapshot().circle:
                            raise RuntimeError('DualSense Circle pressed')
                        pose = feed.latest(tick)
                        if pose and abs(pose.yaw_rate_degps)<2 and math.hypot(pose.vx_mps,pose.vy_mps)<.005:
                            if stationary_at is None:
                                stationary_at = tick
                            elif tick-stationary_at>=2.5:
                                pose_generation = pose.generation
                                break
                        else:
                            stationary_at = None
                    else:
                        raise RuntimeError('No 2.5 second stationary ODOM start window')
                    if a.auto_return_log:
                        guard = lidar_guard()
                        auto_straight.check_lidar(time.monotonic(), guard, False)
                        estimate = auto_straight.estimate_at_wall(pose, guard)
                        test_event('return_reference_ready', x_m=estimate.x_m, y_m=estimate.y_m, yaw_deg=estimate.yaw_deg)
                    if auto_straight and auto_straight.course is not None:
                        guard = lidar_guard()
                        auto_straight.check_lidar(time.monotonic(), guard, False)
                        lateral, yaw = auto_straight.course.start_error(guard, limits.right_wall_align_deg)
                        test_event('course_reference_ready', lateral_m=lateral, yaw_error_deg=yaw)
                    if a.align_start_log:
                        along = auto_straight.check_start_reference(pose)
                        test_event('start_realign_reference_ready', along_m=along)
                    if high_speed_manual or extended_straight:
                        relay_limit = link.bus.status.get('rc_wheel_limit_rpm', 0) if link.bus.status else 0
                        if relay_limit < a.central_v2_wheel_rpm:
                            raise RuntimeError(f'Central V2 relay reports {relay_limit or "unknown"} rpm; requested {a.central_v2_wheel_rpm:g} rpm')
                    if manual:
                        test_event('manual_waiting_for_options', heading_profile=a.manual_heading_profile,
                                   top_speed=bool(top_speed), wheel_cap_rpm=a.central_v2_wheel_rpm,
                                   drive_tag=a.tag)
                    else:
                        test_event('straight_waiting_for_options', direction=straight)
                if a.central_v2 and a.run:
                    deadline=None if roundtrip or manual else time.monotonic()+(60 if straight else 3)
                    options_released=False
                    while deadline is None or time.monotonic()<deadline:
                        link.poll(.002)
                        snapshot=reader.snapshot()
                        if operator_session and snapshot.circle:
                            raise RuntimeError('DualSense Circle pressed')
                        if not snapshot.options:
                            options_released=True
                        start_requested=(options_released and snapshot.options) if operator_session else not snapshot.options
                        if (snapshot.connected and snapshot.neutral and not snapshot.deadman and
                            start_requested and not snapshot.circle and
                            link.bus.safe(time.monotonic()) and link.bus.status["motor_en"]==0):
                            auto_generation = reader.generation
                            if operator_session:
                                pose=feed.latest(time.monotonic())
                                if (pose is None or pose.generation!=pose_generation or
                                        math.hypot(pose.vx_mps,pose.vy_mps)>=.005 or
                                        abs(pose.yaw_rate_degps)>=2):
                                    raise RuntimeError('ODOM did not confirm a stationary start')
                            if auto:
                                check_auto_controller(snapshot, reader.generation, auto_generation)
                                if link.bus.latest(time.monotonic()) is None:
                                    continue
                                test_event('spin_auto_power_requested', wheel_limit_rpm=15)
                            # Manual RC also shows the purple driving display (ID02) and latches the
                            # yellow fault display (ID09) on a guard stop, same as the automatic runner.
                            if (auto_straight or manual) and link.bus.status.get("led_auto_capable"):
                                link.bus.command("power-hold-auto")
                            else:
                                link.bus.command("power-hold" if roundtrip or manual else "power")
                            if manual:
                                test_event('manual_power_requested')
                            if straight:
                                test_event('straight_power_requested', direction=straight)
                            break
                        time.sleep(.005)
                    else:
                        raise RuntimeError("Central V2 or controller is not ready at neutral")
                    started=time.monotonic()
                power_seen=False
                ab_phase=a.central_v2_spin_ab
                ab_rotation_at=None
                ab_done_at=None
                ab_cut=False
                straight_started=False
                straight_released=False
                straight_ready_announced=False
                straight_arm_sent=False
                roundtrip_motion=0
                policy_sample=None
                last_led_status=None
                last_command_mode=drive_mode.mode
                while not a.seconds or time.monotonic()-started<a.seconds:
                    tick=time.monotonic();link.poll(.002);snap=reader.snapshot();healthy=link.healthy()
                    feedback = None
                    if healthy:
                        feedback=[link.states[u][1][6]/1000-offsets[u-1] if u in link.states else 0 for u in (1,2,3)]+[link.states[u][1][8]/1000*wheel_sign[u-1] if u in link.states else 0 for u in (1,2,3)]
                    if auto:
                        check_auto_controller(snap, reader.generation, auto_generation)
                    if operator_session:
                        if manual and snap.circle:
                            test_event('manual_end', reason='DualSense Circle pressed')
                            break
                        if snap.circle:
                            if roundtrip:
                                test_event('straight_end', direction=straight, reason='DualSense Circle pressed')
                                break
                            raise RuntimeError('DualSense Circle pressed')
                        if (reader.generation!=auto_generation or snap.sample_age_ms is None or
                                snap.sample_age_ms >= 100):
                            raise RuntimeError('DualSense connection or fresh input lost')
                        pose=feed.latest(time.monotonic())
                        if pose is None or pose.generation!=pose_generation:
                            raise RuntimeError('ODOM lost or changed generation')
                    if manual and not armed and tick - started > 5:
                        raise RuntimeError('Manual session did not arm within five seconds')
                    if float_profile:
                        # Operator snapshot -> scripted R1/sticks after arming; FloatStop on any doubt.
                        snap = float_profile.apply(
                            tick, snap, armed, initial_steering.done, pose,
                            steer_deg=feedback[:3] if feedback is not None and set(a.units) == {1, 2, 3} else None)
                        if snap == 'done':
                            test_event('manual_end', reason='float profile completed')
                            break
                        limiter.set_full()       # steps are validated against the session cap (incl. high-speed levels)
                    estop_ok=True
                    if a.central_v2:
                        tick=time.monotonic()
                        estop_ok=link.bus.safe(tick)
                        motor_en=bool(link.bus.status and link.bus.status["motor_en"])
                        if auto_straight and link.bus.status and "led_fresh" in link.bus.status:
                            led_status = (link.bus.status["led_fresh"], link.bus.status["led_display"])
                            if led_status != last_led_status:
                                test_event('auto_led_status', fresh=led_status[0], display=led_status[1])
                                last_led_status = led_status
                        power_seen=power_seen or motor_en
                        healthy=healthy and motor_en
                        if a.run and (not snap.connected or not estop_ok or (power_seen and not motor_en)):
                            raise RuntimeError("Central V2 power, E-stop or controller lost")
                    old_percent=limiter.percent;speed_scale=limiter.update(snap.connected,snap.dpad_x)
                    if manual:
                        speed_scale = limiter.wheel_limit_rpm(a.central_v2_wheel_rpm) / WHEEL_MAX_RPM
                    elif a.central_v2:
                        speed_scale = min(speed_scale, a.central_v2_wheel_rpm / WHEEL_MAX_RPM)
                    wheel_limit_rpm = WHEEL_MAX_RPM * speed_scale
                    spin_cap = manual_spin_limit_rpm(wheel_limit_rpm) if manual else wheel_limit_rpm
                    if limiter.percent!=old_percent:
                        event=dict(event="speed_limit",percent=limiter.percent,wheel_limit_rpm=round(WHEEL_MAX_RPM*speed_scale))
                        if manual:
                            event["spin_limit_rpm"] = spin_cap
                        emit(json.dumps(event),flush=True);log.write(json.dumps(event)+"\n")
                    if reader.generation!=generation:
                        generation=reader.generation;bridge.lib.rc_rebind(bridge.context)
                    age=round(snap.sample_age_ms) if snap.sample_age_ms is not None else 0xffffffff
                    sample=snap.sample_sequence
                    new_policy_sample=sample!=policy_sample
                    stationary=healthy and all(abs(link.states[u][1][8])<1000 and abs(link.states[u][1][7])<3000 for u in a.units)
                    if operator_session:
                        if armed and not healthy:
                            raise RuntimeError('Drive feedback lost during operator session')
                        stationary = stationary and abs(pose.yaw_rate_degps)<2 and math.hypot(pose.vx_mps,pose.vy_mps)<.005
                    if auto:
                        pose = feed.latest(tick)
                        if pose is None or yawfb.status()['sign_failed']:
                            raise RuntimeError('ODOM lost or rotation direction mismatch')
                        if auto.options_sent and not healthy:
                            raise RuntimeError('Drive feedback lost during automatic trial')
                        stationary = stationary and abs(pose.yaw_rate_degps) < 2
                    if stationary:
                        if stopped_since is None:stopped_since=tick
                    else:stopped_since=None
                    if top_speed and armed:
                        if top_speed.started and top_speed.release is None:
                            top_speed.observe(tick, pose)
                            if not snap.deadman:
                                top_speed.release = (tick, pose)
                                test_event('top_speed_release', speed_mps=math.hypot(pose.vx_mps, pose.vy_mps))
                        if top_speed.release is not None:
                            if stopped_since is not None and tick - max(stopped_since, top_speed.release[0]) >= .35:
                                test_event('top_speed_complete', **top_speed.summary(max(stopped_since, top_speed.release[0]), pose))
                                break
                            if tick - top_speed.release[0] >= 5:
                                raise RuntimeError('Top-speed run did not reach standstill after R1 release')
                        ry = min(0.0, snap.right_y) if top_speed.release is None else 0.0
                        snap = replace(snap, left_x=0.0, right_x=0.0, right_y=ry,
                                       neutral=(ry == 0) if initial_steering.done else snap.neutral,
                                       deadman=snap.deadman and top_speed.release is None)
                    ready_to_arm=stopped_since is not None and tick-stopped_since>=.35
                    if (straight and not straight_ready_announced and
                            ready_to_arm):
                        test_event('straight_ready', direction=straight)
                        straight_ready_announced=True
                    if straight and not roundtrip and straight_started and not straight_released and not snap.deadman:
                        straight_released=True
                        stopped_since=None
                        test_event('straight_release', direction=straight)
                    if straight_released and stopped_since is not None and tick-stopped_since>=2.5:
                        test_event('straight_stopped', direction=straight)
                        break
                    if ab_phase in ('A','B') and ab_rotation_at is not None:
                        if not ab_cut and tick-ab_rotation_at>=1.5:
                            ab_cut=True
                            if auto:
                                stopped_since = None
                            event=dict(event='spin_ab_release',phase=ab_phase,t=tick)
                            emit(json.dumps(event));log.write(json.dumps(event)+"\n")
                        if not auto and not snap.deadman:
                            ab_cut=True
                        stop_dwell = 1.8 if auto else .1
                        if ab_cut and snap.neutral and not snap.deadman and stopped_since is not None and tick-stopped_since>=stop_dwell:
                            if ab_phase=='A':
                                ab_phase='B'
                                ab_rotation_at=None
                                ab_cut=False
                            else:
                                ab_phase='done'
                                ab_done_at=tick
                            event=dict(event='spin_ab_phase',phase=ab_phase,t=tick)
                            emit(json.dumps(event));log.write(json.dumps(event)+"\n")
                    if ab_done_at is not None and (auto or tick-ab_done_at>=1.8):
                        break
                    if auto_straight:
                        guard=lidar_guard()
                        if guard is not None:
                            log.write(json.dumps(dict(t=tick,lidar_guard=guard))+"\n")
                        steer = ([link.states[u][1][6] / 1000 - offsets[u - 1] for u in a.units]
                                 if armed and auto_straight.prepare_forward else None)
                        if isinstance(auto_straight, GroundSteer) and armed:
                            for unit in a.units:
                                at, currents = link.motor_currents.get(unit, (0., ()))
                                if tick - at > .35 or len(currents) != 2 or max(map(abs, currents)) >= 4000:
                                    raise GuardStop(f'ID{unit} ground steering current unavailable or at limit')
                        if auto_straight.prepare_forward:
                            out = auto_straight.update(tick, snap, pose, guard, armed, stationary, steer_deg=steer)
                        else:
                            out = auto_straight.update(tick, snap, pose, guard, armed, stationary)
                        if out=='done':
                            reason = 'automatic plan completed'
                            if a.auto_return_log:
                                reason = 'saved-origin return completed'
                            elif a.auto_stop_after_out:
                                reason = 'automatic outbound completed'
                            elif a.auto_align_only:
                                reason = 'automatic wall alignment completed'
                            test_event('straight_end', direction=straight, reason=reason)
                            break
                        snap,auto_rpm=out
                    if auto:
                        snap = auto.update(
                            snap, tick, ready=ready_to_arm and new_policy_sample,
                            armed=armed, phase=ab_phase, cut=ab_cut,
                            rotating=ab_rotation_at is not None)
                    options = snap.options and a.run
                    if operator_session:
                        options=(ready_to_arm and new_policy_sample and not straight_arm_sent and
                                 not snap.options and snap.neutral and not snap.deadman)
                    buttons=(1 if snap.connected else 0)|(2 if options else 0)|(4 if snap.circle else 0)|(8 if snap.deadman else 0)|(16 if snap.neutral else 0)
                    health=((1 if estop_ok else 0)|4|8)|(2|16 if healthy else 0)|(32 if stopped_since is not None and tick-stopped_since>=.1 else 0)
                    bits,new_epoch,state,reason=bridge.policy(int(tick*1000)&0xffffffff,sample,age,buttons,health,prepared)
                    policy_sample=sample
                    if bits&8:
                        if operator_session:
                            straight_arm_sent = True
                        if straight:
                            test_event('straight_arm_accepted', direction=straight)
                        epoch=new_epoch;prepared=0;armed=False;seq=0;steering_started=False
                        angles=[link.states[u][1][6]/1000-offsets[u-1] if u in link.states else 0 for u in (1,2,3)];bridge.seed(angles);targets=[[0.0]*4 for _ in range(3)]
                        link.prepare(boot,epoch)
                        prepared=epoch
                    active=bool(bits&(1|32)) and prepared==epoch and epoch!=0
                    if active:
                        if not healthy:raise RuntimeError('Drive lost')
                        all_permitted=all((r:=link.ack(u,boot,epoch)) and r[4]&3==3 for u in a.units)
                        if armed and not all_permitted:raise RuntimeError('Node permission lost')
                        if bits&2 and all_permitted and not armed:
                            armed=True
                            if straight:
                                test_event('straight_armed', direction=straight)
                            if manual:
                                test_event('manual_armed')
                        if bits&4 and all_permitted:steering_started=True
                        if not snap.deadman or state not in (2,3):steering_started=False
                        tracking=steering_started and snap.deadman and all_permitted
                        prepare_steer = initial_steering is not None and not initial_steering.done
                        align_tracking = False
                        if prepare_steer and armed:
                            align_tracking = initial_steering.update(tick, feedback[:3], deadman=snap.deadman,
                                                                     neutral=snap.neutral)
                            if initial_steering.done:
                                test_event('manual_steering_ready')
                        wall_motion = auto_straight.wall_motion if auto_straight else None
                        active_twist = float_profile.active_twist() if float_profile else None
                        mode_speeds = feedback[3:] + [row[3] for row in targets]
                        if manual_ramp and manual_ramp.wheel_rpm:
                            # Finish braking before changing between parallel and spin postures.
                            mode_speeds.append(DriveMode.SLOW_RPM)
                        mode='spin' if wall_motion == 'spin' else 'trajectory' if active_twist is not None else 'parallel' if straight or top_speed or prepare_steer else drive_mode.update(snap.left_x,snap.right_x,snap.right_y,mode_speeds,tick)
                        if mode!=last_command_mode:
                            if manual_ramp:
                                manual_ramp.reset()
                            last_command_mode=mode
                            event=dict(event='drive_mode',mode=mode);emit(json.dumps(event));log.write(json.dumps(event)+"\n")
                        go=bits&4 and tracking and not prepare_steer
                        if ab_phase is not None and (ab_phase=='done' or ab_cut or mode!='spin' or snap.right_x>=0):
                            go=False
                            tracking=False
                        log.write(json.dumps(dict(t=tick,input=dict(lx=round(snap.left_x,3),rx=round(snap.right_x,3),ry=round(snap.right_y,3),deadman=bool(snap.deadman)),mode=mode,pending=drive_mode.pending))+"\n")
                        dt=min(.03,max(.001,tick-last_step))
                        # Ready + neutral can carry an in-progress stop only while R1 stays held.
                        ramp_permitted = bool(armed and tracking and not prepare_steer
                                              and (go or (state == 2 and snap.neutral)))
                        if not operator_session:
                            pose=feed.latest(tick) if feed else None
                        slowest=min(abs(feedback[2+u]) for u in a.units)
                        if mode=='spin':
                            if travel_ramp:
                                travel_ramp.reset()
                            spin_rpm=spin_reference_rpm(
                                snap.right_x,spin_cap,central_v2=a.central_v2
                            ) if go and drive_mode.pending != 'parallel' else 0.0  # small Y ignored while spinning
                            if wall_motion == 'spin':
                                spin_rpm = math.copysign(auto_rpm, snap.right_x) if go and auto_rpm else 0.0
                            if manual_ramp:
                                requested_rpm = spin_rpm
                                spin_rpm = manual_ramp.update(
                                    spin_rpm, spin_cap, tick, dt, permitted=ramp_permitted)
                            applied=spin_rpm
                            if (ab_phase in ('A','B') and ab_rotation_at is None and
                                spin_rpm<=-8 and slowest>=4 and pose is not None and pose.yaw_rate_degps>=3):
                                ab_rotation_at=tick
                                event=dict(event='spin_ab_rotation',phase=ab_phase,t=tick)
                                log.write(json.dumps(event)+"\n")
                            if feed:
                                yawfb.hold_release()
                                if a.central_v2_spin_feedback:
                                    yawfb.sign_update(tick,spin_rpm,slowest,pose)
                                correction=yawfb.spin(dt,spin_rpm,slowest,pose)
                                if a.central_v2_spin_feedback:
                                    cap=spin_cap if manual else a.central_v2_wheel_rpm
                                    if ab_phase != 'A':
                                        applied=max(-cap,min(cap,correction))
                                    yawfb.spin_last.update(reference_rpm=spin_rpm, applied_rpm=applied)
                                elif not a.central_v2:
                                    applied=correction
                                    yawfb.sign_update(tick,applied,slowest,pose)
                            targets=bridge.spin(applied,headings,tracking,a.units,feedback,dt)
                        elif mode == 'trajectory':
                            if travel_ramp:
                                travel_ramp.reset()
                            if set(a.units) != {1, 2, 3}:
                                raise RuntimeError('Trajectory mode requires all three drive units')
                            if yawfb:
                                yawfb.hold_release()
                            cmd_twist = active_twist if go else (0.0, 0.0, 0.0)
                            targets = bridge.targets(cmd_twist, feedback, dt)
                            targets = limit_wheel_targets(targets, a.central_v2_wheel_rpm)
                        else:
                            # While a spin request is pending, do not travel on the Y component.
                            wheel=-snap.right_y*WHEEL_MAX_RPM*speed_scale if go and drive_mode.pending!='spin' else 0.0
                            angle=-snap.left_x*90.0
                            if manual_ramp:
                                if snap.neutral and ramp_permitted:
                                    angle = manual_ramp.angle_deg
                                angled_request = bool(angle)
                                if a.central_v2_wheel_rpm > 600:
                                    wheel, angle = high_speed_parallel_input(wheel, angle, feedback[3:], targets)
                                requested_rpm = wheel
                                wheel = manual_ramp.update(
                                    wheel, wheel_limit_rpm, tick, dt, permitted=ramp_permitted,
                                    steer_deg=None if angled_request or a.central_v2_wheel_rpm < 600 else feedback[:3])
                                if ramp_permitted:
                                    manual_ramp.angle_deg = angle
                                if not angled_request and not manual_ramp.alignment.done and wheel == 0:
                                    yawfb.hold_release()
                            elif travel_ramp:
                                angled_request = bool(angle)
                                if a.central_v2_wheel_rpm > 600 and not top_speed:
                                    wheel, angle = high_speed_parallel_input(wheel, angle, feedback[3:], targets)
                                if angled_request:
                                    travel_ramp.follow(wheel)
                                else:
                                    wheel = travel_ramp.update(tick, dt, wheel, feedback[:3])
                                    if not travel_ramp.alignment.done:
                                        yawfb.hold_release()
                            if top_speed and wheel > 0 and not top_speed.started:
                                top_speed.started = True
                                top_speed.observe(tick, pose)
                                test_event('top_speed_begin', wheel_limit_rpm=round(WHEEL_MAX_RPM * speed_scale))
                            if prepare_steer:
                                angle = 0.0
                                tracking = align_tracking
                            if straight:
                                direction=(1 if wheel>0 else -1) if roundtrip else (1 if straight=='forward' else -1)
                                moving=go and not straight_released and direction*wheel>0
                                tracking = bool(moving) or (wall_motion == 'forward_setup'
                                                            and armed and all_permitted and snap.deadman)
                                wheel=direction*(auto_rpm if auto_straight else a.central_v2_wheel_rpm)/1.1 if moving else 0.0
                                angle=auto_straight.target_angle if isinstance(auto_straight, GroundSteer) else 0.0
                                sideways = a.auto_position_right or wall_motion in ('left', 'right')
                                if sideways:
                                    right = a.auto_position_right or wall_motion == 'right'
                                    angle = -90.0 if right else 90.0
                                    period = 360 if right else 180
                                    if any(abs(math.remainder(feedback[u - 1] - angle, period)) > 5 for u in a.units):
                                        wheel = 0.0
                                elif auto_straight and moving:
                                    angle = auto_straight.lateral_steer_deg(pose, direction, guard)
                                if roundtrip:
                                    motion=direction if moving else 0
                                    if motion!=roundtrip_motion:
                                        test_event('straight_leg_input', direction=motion)
                                        roundtrip_motion=motion
                                if moving and not straight_started:
                                    straight_started=True
                                    test_event('straight_motion_requested', direction=straight)
                            if feed:
                                # Pose FB trims the travel angle by a few degrees; the hold follows the plan's angle.
                                angled = angle != 0.0 if not (float_profile and float_profile.fb) else \
                                    float_profile.nominal_travel_deg() != 0.0
                                hold_travel = 0.0 if manual and angled else wheel
                                if manual and angled:
                                    yawfb.hold_release()
                                if wall_motion in ('left', 'right'):
                                    yawfb.hold_release()
                                course = auto_straight.course if auto_straight else None
                                hold_pose, hold_target = pose, None
                                if pose is not None and course is not None and course.origin is not None:
                                    hold_pose, hold_target = course.heading_feedback(pose)
                                elif float_profile and float_profile.heading_target_deg() is not None:
                                    hold_target = float_profile.heading_target_deg()
                                yaw_rpm=0.0 if a.auto_position_right or wall_motion in ('left', 'right') else yawfb.hold(
                                    tick,dt,hold_travel,hold_pose,target_deg=hold_target)
                                if operator_session and yawfb.status()['hold_disabled']:
                                    raise RuntimeError('Straight heading diverged by 10 degrees')
                                if operator_session:
                                    yawfb.hold_last.update(reference_rpm=wheel, applied_yaw_rpm=yaw_rpm,
                                                           lateral_steer_deg=angle if not a.auto_position_right else 0.0)
                                    log_hold_target(yawfb.hold_last, hold_target, course, pose, hold_pose)
                                if a.central_v2 and not operator_session:
                                    targets=bridge.parallel(wheel,angle,tracking,a.units,feedback,dt)
                                else:
                                    targets=bridge.parallel_yaw(wheel,angle,yaw_rpm,headings,tracking,a.units,feedback,dt)
                            else:targets=bridge.parallel(wheel,angle,tracking,a.units,feedback,dt)
                        if feed:
                            st=yawfb.status()
                            for name,hit in (('yaw_sign_confirmed',st['effective_sign'] is not None),('yaw_sign_mismatch_feedback_off',st['sign_failed']),('heading_hold_diverged_off',st['hold_disabled'])):
                                if hit and name not in odom_events:
                                    odom_events.add(name);event=dict(event=name,sign=st['sign']);emit(json.dumps(event));log.write(json.dumps(event)+"\n")
                            log.write(json.dumps(dict(t=tick,odom=None if pose is None else dict(yaw_deg=pose.yaw_deg,rate_degps=pose.yaw_rate_degps,age_ms=round((tick-pose.received_s)*1000,1),gen=pose.generation),
                                                      ab_phase=ab_phase,yaw=st,hold=yawfb.hold_last if mode not in ('spin', 'trajectory') else None,spin=yawfb.spin_last if mode=='spin' else None))+"\n")
                        if manual_ramp:
                            log.write(json.dumps(dict(t=tick, wheel_ramp=dict(
                                requested_rpm=requested_rpm, reference_rpm=manual_ramp.wheel_rpm,
                                permitted=ramp_permitted)))+"\n")
                        if high_speed_manual:
                            targets = limit_wheel_targets(targets, spin_cap if mode == "spin" else WHEEL_MAX_RPM * speed_scale)
                        if auto_straight:
                            targets = limit_wheel_targets(targets, a.central_v2_wheel_rpm)
                        tapered_back = (auto_straight and auto_straight.phase == 'back'
                                        and auto_straight.return_speed and (fast_return or not a.auto_return_log))
                        if tapered_back and auto_rpm > 0:
                            targets = limit_wheel_targets(targets, auto_rpm)
                        wire_targets=[[row[0]+offsets[i],row[1],row[2],
                                       0.0 if wall_motion == 'forward_setup' else row[3]*wheel_sign[i]]
                                      for i,row in enumerate(targets)]
                        seq+=1;link.cycle(boot,epoch,seq,wire_targets)
                        if bits&2 and not armed:
                            pending=[u for u in a.units if not ((r:=link.ack(u,boot,epoch)) and r[4]&2)]
                            if pending:
                                u=pending[0];link.send(0x430+u,struct.pack('<QQQII',boot,epoch,link.boots[u],epoch,1))
                            # Keep zero trajectories/COMMIT flowing during permission
                            # negotiation. OperationController owns the fixed 2s deadline;
                            # no blocking wait or timeout extension on retries.
                            link.poll(.002)
                    elif was_active:
                        link.stop();prepared=0;armed=False
                        if auto or operator_session:
                            raise RuntimeError(f'Operation controller stopped: state={state}, reason={reason}')
                    was_active=active;last_step=tick
                    if tick-last_print>=.5:
                        emit(json.dumps(dict(mode='run' if a.run else 'monitor',control='parallel_steer+spin'+('+odom' if feed else ''),odom_fresh=None if not feed else feed.latest(tick) is not None,yaw_sign=yawfb.status()['effective_sign'] if yawfb else None,drive_mode=drive_mode.mode,connected=snap.connected,transport=snap.transport,input_age_ms=age,neutral=snap.neutral,healthy=healthy,state=state,reason=reason,epoch=epoch,units=a.units,armed=armed,limiter_percent=limiter.percent,wheel_limit_rpm=round(WHEEL_MAX_RPM*speed_scale))),flush=True);last_print=tick
                    sleep(max(0,.01-(time.monotonic()-tick)))
                if auto:
                    if ab_phase != 'done':
                        raise RuntimeError(f'Automatic test time limit reached in trial {ab_phase}')
                    test_event('spin_auto_stop', reason='both_trials_completed')
                if straight and not roundtrip:
                    if not straight_released:
                        raise RuntimeError('Powered window ended before the operator stopped the leg')
                    test_event('straight_end', direction=straight, reason='power_window_or_settled')
            except BaseException as error:
                auto_test_fault = not isinstance(error, KeyboardInterrupt)
                if manual:
                    test_event('manual_end', reason=str(error) or type(error).__name__)
                if auto:
                    test_event('spin_auto_stop', reason=str(error) or type(error).__name__)
                if straight:
                    test_event('straight_end', direction=straight, reason=str(error) or type(error).__name__)
                raise
            finally:
                try:
                    if a.run:
                        try:
                            status = link.bus.status if (auto_straight or manual) else None
                            if status and status.get("led_test_result_capable"):
                                try:
                                    link.bus.command("test-fault" if auto_test_fault else "test-end")
                                except (OSError, RuntimeError) as exc:
                                    test_event('auto_led_result_tx_failed', reason=str(exc))
                        finally:
                            link.stop()
                finally:
                    try:
                        link.bus.shutdown()
                        if straight and sys.exc_info()[0] is None:
                            post = OdomFeed(port)
                            post.on_record = lambda r: writer.write(json.dumps(dict(odom_rec=r)) + "\n")
                            post.start()
                            try:
                                time.sleep(3)
                                if post.error or post.latest(time.monotonic()) is None:
                                    raise RuntimeError('No post-stop ODOM capture')
                            finally:
                                post.stop()
                    finally:
                        if odom_monitor is not None:
                            writer.write(json.dumps(dict(event='odom_monitor_end', dropped=dropped_mirror)) + "\n")
                        writer.close()
    finally:
        reader.stop();bridge.close();console.close()
        if feed and not a.central_v2:feed.stop()
        if yawfb:yawfb.close()
        if guard_sock:guard_sock.close()
        if trace:trace.save(a.timing_output)

if __name__=='__main__':
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    try:main()
    except KeyboardInterrupt:pass
