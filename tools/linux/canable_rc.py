#!/usr/bin/env python3
"""Legacy CANable direct-bench entry point (output-disabled monitoring by default).

Direct powered tests require --run and --external-power-bench. Current robot
sessions use drive_rc.py over Central V2 USB. --central-v2 also selects that
connection here for compatibility with existing commands.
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
from contextlib import contextmanager, nullcontext
import can
from can.interfaces.slcan import slcanBus
from evdev import ecodes
from serial import SerialException
from dualsense_control import ControlConfig, DualSenseMapper, DualSenseReader, _transport_name, response_curve
from rc_timing import TimingTrace, TimedLog, AsyncWriter
from odom_feedback import OdomFeed, YawFeedback, STALE_S as ODOM_STALE_S
from auto_straight import (AutoReturn, AutoStraight, GroundSteer, GuardStop, Limits, RETURN_APPROACH_RPM,
                           RETURN_MAX_RPM, controller_fingerprint, load_plan)
from float_profile import FloatProfile, load_profile
GROUNDED_PROFILE_MAX_RPM = 100
from local_pose import load_reference
import socket
from central_v2_rc import CentralV2Bus, CentralV2Error, STATUS_TIMEOUT_S

ROOT = Path(__file__).resolve().parents[2]
STATE = struct.Struct('<QQQIIIiiiiiHHI')
STATE_TIMEOUT_S = .10
READY_TIMEOUT_S = .35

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
        if any(abs(math.remainder(angle, 360)) > 5 for angle in steer_deg):
            self.aligned_since = None
        elif self.aligned_since is None:
            self.aligned_since = tick
        if neutral and self.aligned_since is not None and tick - self.aligned_since >= .15:
            self.done = True
        elif tick - self.requested_at >= 5:
            raise RuntimeError('Manual steering did not reach the forward posture')
        return True


class StraightTravelRamp:
    """Settle the steering before straight travel and limit acceleration in either direction."""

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
        self.wheel_rpm = min(abs(demand), self.wheel_rpm + 400.0 * dt)
        return direction * self.wheel_rpm


class BlendedManualInput:
    """Slew the two body commands independently as the right stick crosses axes."""

    TRAVEL_SLEW_RPM_S = 400.0
    YAW_SLEW_RPM_S = 180.0

    def __init__(self):
        self.travel = 0.0
        self.yaw = 0.0

    @staticmethod
    def approach(previous, demand, step):
        return previous + max(-step, min(step, demand - previous))

    def update(self, snap, go, travel_cap, spin_cap, dt):
        if not go or (snap.right_x == 0.0 and snap.right_y == 0.0):
            self.travel = self.yaw = 0.0
        else:
            self.travel = self.approach(self.travel, -snap.right_y * travel_cap,
                                        self.TRAVEL_SLEW_RPM_S * dt)
            self.yaw = self.approach(self.yaw, spin_reference_rpm(snap.right_x, spin_cap, central_v2=True),
                                     self.YAW_SLEW_RPM_S * dt)
        self.travel = max(-travel_cap, min(travel_cap, self.travel))
        self.yaw = max(-spin_cap, min(spin_cap, self.yaw))
        return self.travel, self.yaw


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
    REQUIRED_AXES = (ecodes.ABS_X, ecodes.ABS_RX, ecodes.ABS_RY, ecodes.ABS_HAT0X)

    def __init__(self):
        super().__init__(ParallelMapper(ControlConfig(minimum_speed_scale=1.0, max_linear_speed_mps=LINEAR_MAX_MPS, max_angular_speed_rad_s=LINEAR_MAX_MPS/.25)))
        self.generation = 0

    def sample(self):
        with self._lock:
            return self.mapper.snapshot(), self.generation

    def _initialize_from_device(self, device):
        self._sample_device(device, reconnect=True)

    def _sample_device(self, device, *, reconnect=False):
        now = time.monotonic()
        keys = set(device.active_keys())
        axes = {code: device.absinfo(code) for code in self.REQUIRED_AXES}
        if any(info is None or info.max <= info.min for info in axes.values()):
            raise OSError('DualSense required axis unavailable')
        with self._lock:
            if reconnect:
                self.generation += 1
                self.mapper.set_connected(True, device_path=device.path, device_name=device.name,
                                          transport=_transport_name(device), controller_id=device.uniq or '')
            for code, info in axes.items():
                self.mapper.update_axis(code, info.value, info.min, info.max, now=now)
            for code in (ecodes.BTN_TR, ecodes.BTN_START, ecodes.BTN_MODE, ecodes.BTN_EAST):
                self.mapper.update_button(code, code in keys, now=now)

    def _read_device(self, device):
        while not self._stop.is_set():
            ready, _, _ = select.select([device.fd], [], [], .02)
            if ready:
                # Publish a complete application snapshot after draining events.
                for _ in device.read():
                    pass
            self._sample_device(device)
            self._stop.wait(.005)


def fresh_input(snapshot):
    return (snapshot.connected and snapshot.sample_age_ms is not None and
            0 <= snapshot.sample_age_ms < 100)


class OptionsStart:
    def __init__(self):
        self.generation = None
        self.released = False

    def update(self, snapshot, generation):
        if generation != self.generation or not fresh_input(snapshot):
            self.generation = generation
            self.released = False
        if not fresh_input(snapshot):
            return False
        pressed = self.released and snapshot.options
        self.released = not snapshot.options
        return pressed


class DriveFault(RuntimeError):
    def __init__(self, code, message, *, units=()):
        super().__init__(message)
        self.code = code
        self.units = units


class LogStorageError(OSError):
    """The required session log could not be written or flushed."""


class SessionWriter(AsyncWriter):
    def write(self, text):
        try:
            super().write(text)
        except Exception as error:
            raise LogStorageError(f'Session log write failed: {error}') from error

    def close(self):
        try:
            super().close()
        except Exception as error:
            raise LogStorageError(f'Session log close failed: {error}') from error

class Bridge:
    def __init__(self, boot):
        self.lib = ct.CDLL(str(ROOT/'central_firmware/build/canable-rc/libcanable_rc_bridge.so'))
        self.lib.rc_create.argtypes=[ct.c_uint64]; self.lib.rc_create.restype=ct.c_void_p
        self.lib.rc_destroy.argtypes=[ct.c_void_p]; self.lib.rc_rebind.argtypes=[ct.c_void_p]
        self.lib.rc_seed.argtypes=[ct.c_void_p,ct.POINTER(ct.c_float)]
        self.lib.rc_policy.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_uint64,ct.c_uint32,ct.c_uint32,ct.c_uint32,ct.c_uint64,ct.POINTER(ct.c_uint64)]
        self.lib.rc_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_float,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_parallel_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_parallel_yaw_targets.argtypes=[ct.c_void_p,ct.c_float,ct.c_float,ct.c_float,ct.POINTER(ct.c_float),ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.lib.rc_spin_targets.argtypes=[ct.c_void_p,ct.c_float,ct.POINTER(ct.c_float),ct.c_uint32,ct.c_uint32,ct.POINTER(ct.c_float),ct.c_float,ct.POINTER(ct.c_float)]
        self.context=self.lib.rc_create(boot)
    def seed(self, angles): self.lib.rc_seed(self.context,(ct.c_float*3)(*angles))
    def policy(self, now, sequence, age, buttons, health, prepared):
        out=(ct.c_uint64*4)(); self.lib.rc_policy(self.context,now,sequence,age,buttons,health,prepared,out); return list(out)
    def targets(self, twist, feedback, dt):
        out=(ct.c_float*12)()
        if not self.lib.rc_targets(self.context,*twist,(ct.c_float*6)(*feedback),dt,out): raise RuntimeError('IK/trajectory rejected')
        return [list(out)[i*4:i*4+4] for i in range(3)]
    def enable_blended(self):
        self.lib.rc_blended_targets.argtypes = [
            ct.c_void_p, ct.c_float, ct.c_float, ct.c_float, ct.c_float,
            ct.POINTER(ct.c_float), ct.POINTER(ct.c_float), ct.c_float, ct.POINTER(ct.c_float),
        ]

    def blended(self, wheel, angle, yaw, cap, headings, feedback, dt):
        out = (ct.c_float * 12)()
        if not self.lib.rc_blended_targets(self.context, wheel, angle, yaw, cap,
                                           (ct.c_float * 3)(*headings), (ct.c_float * 6)(*feedback), dt, out):
            raise RuntimeError('Blended manual trajectory rejected')
        return [list(out)[i:i+4] for i in range(0, 12, 4)]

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
            if lagging:
                raise DriveFault('drive_apply_stall',
                                 f'Drive units {lagging} did not apply sequence {sequence} within {self.LIMIT*1000:.0f} ms',
                                 units=lagging)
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
    on_state = None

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
            now = time.monotonic()
            received_at = self.bus.frame_at if self.central_v2 else now
            d=bytes(m.data);ident=m.arbitration_id
            if ident-0x2b0 in self.units and len(d)==64:
                u=ident-0x2b0;v=STATE.unpack(d)
                if u in self.boots and self.boots[u]!=v[2]:
                    raise DriveFault('drive_unit_restart', f'ID{u} restarted ({self.boots[u]} -> {v[2]}); restart operator process',
                                     units=[u])
                old=self.states.get(u)
                if old and v[3]<=old[1][3]:continue
                self.boots[u]=v[2];self.states[u]=(received_at,v)
                if now - received_at < STATE_TIMEOUT_S and self.session==(v[0],v[1]):self.watch.confirm(u,v[4])
            elif ident-0x400 in self.units and len(d)==32:
                u=ident-0x400;boot,tag,version,caps=struct.unpack_from('<QIII',d)
                if d[20]!=u or any(d[21:24]) or any(d[28:]) or struct.unpack_from('<I',d,24)[0]:continue
                self.hello[u]=(boot,tag,version,caps)
            elif ident-0x420 in self.units and len(d)==48 and not any(d[40:]):
                v=struct.unpack_from('<QQQIIII',d);u=ident-0x420
                self.ready[u]=(received_at,v)
                if now - received_at < READY_TIMEOUT_S and v[2]==self.boots.get(u) and self.session==(v[0],v[1]):self.watch.confirm(u,v[6])
            elif ident-0x2d0 in self.units and len(d)==64:
                # Preserve raw DIAG (mode current commands, motor feedback and
                # validity) for load analysis; it does not establish health or
                # acknowledge a trajectory.
                self.motor_currents[ident-0x2d0] = (received_at, struct.unpack_from('<hh', d, 36))
            elif ident-0x2e0 in self.units and len(d)==8:
                # CAN health (dev13+): TEC/REC, bus-off counts, error flags per bus.
                # Logged and kept for display only; never establishes health.
                self.can_health[ident-0x2e0]=(received_at,decode_can_health(d))
            else:continue
            self.log.write(json.dumps(dict(t=received_at,id=hex(ident),data=d.hex()))+'\n')
            if ident - 0x2b0 in self.units and self.on_state is not None:
                self.on_state(u, received_at, v)
            if predicate is not None and predicate():return
            if now>=until:return
        raise RuntimeError('CAN receive backlog')
    def unit_issues(self, u, now, *, motor_feedback=True):
        if u not in self.states:
            return ['state_missing']
        at, values = self.states[u]
        issues = []
        if now - at >= STATE_TIMEOUT_S:
            issues.append('state_stale')
        if u not in self.hello:
            issues.append('hello_missing')
        elif self.hello[u] != (values[2], self.tag, 2, 1):
            issues.append('hello_mismatch')
        if values[13]:
            issues.append('state_error')
        if not values[11] & 32:
            issues.append('uncalibrated')
        valid = 31 if motor_feedback else 1
        if values[12] & valid != valid:
            issues.append('feedback_invalid')
        return issues

    def healthy(self, *, motor_feedback=True):
        now = time.monotonic()
        return not any(self.unit_issues(u, now, motor_feedback=motor_feedback) for u in self.units)

    def fault_evidence(self, now, *, motor_feedback=True):
        units = {}
        for u in self.units:
            state = self.states.get(u)
            health = self.can_health.get(u)
            hello = self.hello.get(u)
            ready = self.ready.get(u)
            units[u] = dict(
                issues=self.unit_issues(u, now, motor_feedback=motor_feedback),
                state_age_ms=None if state is None else round((now - state[0]) * 1000, 1),
                node_boot=None if state is None else state[1][2],
                state_sequence=None if state is None else state[1][3],
                applied_sequence=self.watch.applied.get(u),
                status_flags=None if state is None else state[1][11],
                validity=None if state is None else state[1][12],
                error_flags=None if state is None else state[1][13],
                hello_build=None if hello is None else f'{hello[1]:08x}',
                ready_age_ms=None if ready is None else round((now - ready[0]) * 1000, 1),
                ready_flags=None if ready is None else ready[1][4],
                can_health=None if health is None else health[1],
                can_health_age_ms=None if health is None else round((now - health[0]) * 1000, 1),
            )
        return units
    def ack(self, u, boot, epoch):
        r=self.ready.get(u)
        if not r or time.monotonic()-r[0]>=READY_TIMEOUT_S:return None  # READY is 10Hz + on change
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
            if time.monotonic()>=end:
                pending = [u for u in self.units if not done(u)]
                raise DriveFault('drive_prepare_timeout', f'PREPARE not acknowledged by drive units {pending}', units=pending)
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
        self.watch.check(self.units, time.monotonic())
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
        self.watch.record_sent(sequence, time.monotonic())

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
    front_posture(data)
    return [((-float(data['front_local_deg'][str(u)])+(0 if data['front_wheel_sign'][str(u)]>0 else 180))+90.0)%360 for u in (1,2,3)]

def load_alignment(path, units):
    if any(u not in (1,2,3) for u in units):raise RuntimeError('Invalid module ID')
    return front_posture(json.loads(Path(path).read_text()))


def check_auto_controller(snapshot, generation, initial_generation):
    if snapshot.circle:
        raise RuntimeError('DualSense Circle pressed')
    if not fresh_input(snapshot) or generation != initial_generation:
        raise DriveFault('controller_input_lost', 'DualSense connection or fresh input lost')
    if not snapshot.neutral or snapshot.deadman or snapshot.options:
        raise RuntimeError('DualSense moved during automatic trial')


def fault_fields(error, link=None, *, snapshot=None, phase, motor_feedback=True, central_v2=True):
    now = time.monotonic()
    code = getattr(error, 'code', 'session_error')
    if isinstance(error, (CentralV2Error, SerialException)):
        code = 'central_usb_session' if (link.central_v2 if link is not None else central_v2) else 'canable_usb_session'
    elif isinstance(error, LogStorageError):
        code = 'log_storage_failed'
    fields = dict(code=code, phase=phase, reason=str(error) or type(error).__name__)
    if snapshot is not None:
        fields['controller'] = dict(connected=snapshot.connected, age_ms=snapshot.sample_age_ms)
    if link is None:
        return fields

    fields['units'] = units = link.fault_evidence(now, motor_feedback=motor_feedback)
    missing = [u for u, evidence in units.items()
               if {'state_missing', 'state_stale'}.intersection(evidence['issues'])]
    serial_age = None
    if link.central_v2:
        bus = link.bus
        fields['central_status'] = bus.status
        fields['central_status_age_ms'] = round((now - bus.status_at) * 1000, 1) if bus.status else None
        fields['odom_fresh'] = bus.latest(now) is not None
        if bus.last_rx_at is not None:
            serial_age = now - bus.last_rx_at
        fields['central_rx_age_ms'] = None if serial_age is None else round(serial_age * 1000, 1)
    scope = None
    if code.startswith('central_'):
        scope = 'central_usb_or_relay'
    elif code.startswith('odom_'):
        scope = 'central_usb_or_relay' if serial_age is not None and serial_age >= ODOM_STALE_S else 'odom_path'
    elif code.startswith('drive_'):
        if len(missing) > 1 or (missing and len(units) == 1):
            scope = 'shared_drive_path'
        elif missing:
            scope = 'unit_feedback_path'
            fields['suspect_units'] = missing
        else:
            affected = getattr(error, 'units', ()) or [u for u, evidence in units.items() if evidence['issues']]
            if affected:
                fields['suspect_units'] = affected
                scope = 'drive_feedback'
    if scope:
        fields['scope'] = scope
    return fields


def finish_resources(*closers):
    """Try every teardown and keep the failure that already ended the session."""
    original = sys.exc_info()[1]
    first = None
    for close in closers:
        try:
            close()
        except Exception as error:
            if first is None:
                first = error
    if first is not None and (original is None or isinstance(original, KeyboardInterrupt)):
        raise first


@contextmanager
def session_log(path):
    log_file = path.open('x')
    try:
        yield log_file
    finally:
        finish_resources(log_file.close)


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


def main(*, central_v2_default=False):
    description = ("Drive and F405 monitoring over Central V2 USB. Output is disabled by default. "
                   "Powered sessions require --run and a compatible relay."
                   if central_v2_default else __doc__)
    p=argparse.ArgumentParser(description=description)
    p.add_argument('--central-v2', action='store_true', default=central_v2_default,
                   help='Use Central V2 USB for drive CAN FD, F405 odometry and motor power control')
    p.add_argument('--central-v2-manual',action='store_true',help='Supervised DualSense driving until Circle, E-stop or input loss')
    p.add_argument('--manual-blended', action='store_true',
                   help='Blend right-stick travel and yaw in manual RC, up to 600 wheel rpm')
    p.add_argument('--manual-top-speed',action='store_true',help='Measure one forward pull and stop after R1 release')
    p.add_argument('--grounded-profile',action='store_true',help='Run a profile on the floor with plan limits max_travel_m (default 0.40, maximum 2.0) and max_yaw_deg (default 10, maximum 180); supports angled travel, steer, spin and rest')
    p.add_argument('--float-profile',help=f'After Options arms manual mode, apply scripted R1/sticks from default or PLAN.json; up to 40 rpm floated or {GROUNDED_PROFILE_MAX_RPM} rpm with --grounded-profile')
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
    p.add_argument('--port', help='Serial port of the selected drive connection (default: detect by USB ID)')
    p.add_argument('--units', nargs='+', type=int, choices=(1,2,3), default=[1,2,3] if central_v2_default else [3])
    p.add_argument('--tag', required=True, help='Expected drive firmware build tag in hexadecimal')
    p.add_argument('--run',action='store_true',help='Enable the selected powered session')
    p.add_argument('--external-power-bench',action='store_true',help='Direct CANable bench with externally controlled motor power' if not central_v2_default else argparse.SUPPRESS)
    p.add_argument('--seconds',type=float,default=0);p.add_argument('--output',required=True)
    p.add_argument('--timing-output',help='Optional timing JSON saved after CAN shutdown; never overwritten')
    p.add_argument('--alignment',default=str(ROOT/'.local/firmware/config/canable-rc-alignment.json'))
    p.add_argument('--odom-feedback', action='store_true',
                   help='Read F405 feedback from a separate Central V2 monitor during a direct CANable session'
                   if not central_v2_default else argparse.SUPPRESS)
    p.add_argument('--odom-port', help='Separate Central V2 serial port for --odom-feedback on a direct CANable bench'
                   if not central_v2_default else argparse.SUPPRESS)
    p.add_argument('--odom-counts', action='store_true',
                   help='Log F405 J4/J5/J6 counts alongside pose (requires Central V2 both-raw support)')
    p.add_argument('--odom-yaw-sign',type=int,choices=(1,-1),help='Spin-model to body yaw sign already verified on this robot; otherwise confirmed by the first spin')
    p.add_argument('--odom-monitor-udp', type=int, metavar='PORT',
                   help='Mirror Central V2 ODOM_STATE to a loopback ROS monitor without waiting')
    p.add_argument('--map-point-port', type=int, help='Local map observation port for one supervised point-goal trial')
    p.add_argument('--map-point-goal', type=float, nargs=2, metavar=('X', 'Y'))
    p.add_argument('--map-origin-return', action='store_true', help='Supervised return to map origin and initial yaw')
    p.add_argument('--map-short-roundtrip', action='store_true',
                   help='Run a supervised round trip via the 1 m station from the home area')
    p.add_argument('--map-roundtrip-via', type=float, nargs=2, metavar=('X', 'Y'),
                   help='Outbound point for a single map round trip to the origin')
    p.add_argument('--map-survey-meters', type=int, choices=(1, 2, 3, 4),
                   help='Collect one complete turn per meter along map +X, then stop at the last station')
    p.add_argument('--map-survey-resume', type=int, help='Resume the remaining turn at a stopped survey station')
    p.add_argument('--map-turn-deg', type=int,
                   help='Rotate in place under the map and LiDAR clearance checks')
    p.add_argument('--map-home-approach', action='store_true', help='Approach the visible home landmark from the 1 m station')
    p.add_argument('--map-return-resume', action='store_true', help='Resume direct return from the surveyed corridor at up to 12 rpm')
    p.add_argument('--map-return-turn-rpm', type=float, help='Separate wheel limit during direct origin-return turns')
    p.add_argument('--map-survey-turn-rpm', type=float, help='Separate wheel limit during survey rotation')
    a=p.parse_args()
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
    if a.manual_blended and (not manual or a.manual_top_speed or a.float_profile):
        p.error('--manual-blended requires unscripted --central-v2-manual')
    if a.manual_blended and a.central_v2_wheel_rpm > 600:
        p.error('--manual-blended supports a wheel cap up to 600 rpm')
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
    if a.timing_output:Path(a.timing_output).parent.mkdir(parents=True,exist_ok=True)
    if a.run and not (a.external_power_bench or a.central_v2):p.error('--run requires --external-power-bench or --central-v2')
    if a.central_v2 and (a.external_power_bench or a.odom_port):
        p.error('--central-v2 uses one USB connection and its own power control')
    if a.central_v2_spin_feedback and not (a.central_v2 and a.run and a.odom_yaw_sign == -1):
        p.error('--central-v2-spin-feedback requires --central-v2 --run --odom-yaw-sign -1')
    straight_plan = (a.auto_plan and not a.auto_position_right and not a.auto_return_log
                     and a.auto_right_wall is None)
    wheel_cap_max = 1200 if manual else (100 if straight_plan else 40)
    if not 0 < a.central_v2_wheel_rpm <= wheel_cap_max:
        p.error(f'--central-v2-wheel-rpm must be in (0, {wheel_cap_max}]')
    high_speed_manual = manual and a.central_v2_wheel_rpm > 40
    extended_straight = bool(straight_plan) and a.central_v2_wheel_rpm > 40
    fast_return = a.auto_return_log is not None and a.central_v2_wheel_rpm > RETURN_APPROACH_RPM
    travel_ramp = StraightTravelRamp() if manual and a.central_v2_wheel_rpm >= 600 else None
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
            float_profile = FloatProfile(load_profile(a.float_profile, a.central_v2_wheel_rpm, a.grounded_profile),
                                         a.central_v2_wheel_rpm, grounded=a.grounded_profile)
        except (OSError, ValueError) as exc:
            p.error(f'--float-profile: {exc}')
    point_trial = None
    if a.map_short_roundtrip and (not a.map_origin_return or a.map_roundtrip_via is not None
            or a.map_survey_meters is not None or a.map_home_approach or a.map_turn_deg is not None):
        p.error('The short map round trip is a standalone origin-return mode')
    map_via = (1., 0.) if a.map_short_roundtrip and not a.map_return_resume else a.map_roundtrip_via
    if a.map_survey_meters is not None and (not a.map_origin_return or a.map_roundtrip_via is not None):
        p.error('Map survey requires origin return mode without a round-trip point')
    if a.map_survey_resume is not None and (a.map_survey_meters is None
            or not 1 <= a.map_survey_resume <= a.map_survey_meters):
        p.error('Survey resume requires a station within the specified survey')
    if a.map_survey_turn_rpm is not None and (a.map_survey_meters is None
            or not 1 <= a.map_survey_turn_rpm <= min(20, a.central_v2_wheel_rpm)):
        p.error('Survey rotation wheel limit must fit the session cap and be within 1–20 rpm')
    if a.map_turn_deg is not None and (not a.map_origin_return or a.map_survey_meters is not None
            or a.map_roundtrip_via is not None or a.map_return_resume or a.map_home_approach
            or a.map_return_turn_rpm is not None or a.central_v2_wheel_rpm > 12
            or not 1 <= abs(a.map_turn_deg) <= 90):
        p.error('A stationary map turn must run by itself at up to 12 rpm and at most 90 degrees')
    if a.map_home_approach and (not a.map_origin_return or a.map_survey_meters is not None
            or a.map_roundtrip_via is not None or a.map_return_resume
            or a.map_point_goal is None or a.map_point_goal[1] != 0
            or not .60 <= a.map_point_goal[0] <= .72):
        p.error('Home approach requires direct return mode with a goal on the surveyed home approach')
    if a.map_return_resume and (not a.map_origin_return or a.map_survey_meters is not None
            or a.map_roundtrip_via is not None
            or (not a.map_short_roundtrip and a.central_v2_wheel_rpm > 12)):
        p.error('Return resume requires direct origin return or a short round trip')
    if a.map_return_turn_rpm is not None and (not a.map_origin_return
            or a.map_survey_meters is not None or a.map_roundtrip_via is not None
            or not 1 <= a.map_return_turn_rpm <= min(12, a.central_v2_wheel_rpm)):
        p.error('Direct origin-return rotation limit must fit the session cap and be within 1–12 rpm')
    map_turn_rpm = a.map_return_turn_rpm or a.map_survey_turn_rpm
    point_cap = 12
    if a.map_survey_meters is not None:
        point_cap = 20
        if a.map_survey_turn_rpm is not None:
            point_cap = 30 if a.map_survey_meters == 1 and a.map_survey_turn_rpm <= 12 else 25
    elif a.map_return_turn_rpm is not None:
        point_cap = 30
    if a.map_roundtrip_via is not None and (not a.map_origin_return
            or not 2.7 <= math.hypot(*a.map_roundtrip_via) <= 3.5):
        p.error('Map round trip requires origin return and an outbound point 2.7–3.5 m from origin')
    if a.map_point_port is not None or a.map_point_goal is not None or a.map_origin_return:
        if (not manual or a.float_profile or top_speed or not a.odom_monitor_udp
                or a.map_point_port is None or not 1 <= a.map_point_port <= 65535
                or a.map_point_goal is None or not all(map(math.isfinite, a.map_point_goal))
                or a.central_v2_wheel_rpm > point_cap):
            p.error(f'Map point trial needs manual Central V2, ODOM monitor, goal/port and wheel cap <={point_cap} rpm')
        from map_point_trial import MapOriginReturn, MapPointTrial
        if a.map_origin_return and not a.map_home_approach and a.map_point_goal != [0., 0.]:
            p.error('Origin return is bound to map (0, 0, 0 degrees)')
        trial_type = MapOriginReturn if a.map_origin_return else MapPointTrial
        trial_options = (dict(via=map_via, survey_meters=a.map_survey_meters,
                              survey_resume=a.map_survey_resume, turn_rpm=map_turn_rpm,
                              return_resume=a.map_return_resume, home_approach=a.map_home_approach,
                              turn_only_deg=a.map_turn_deg, short_roundtrip=a.map_short_roundtrip)
                         if a.map_origin_return else {})
        point_trial = trial_type(a.map_point_port, a.map_point_goal, a.central_v2_wheel_rpm, **trial_options)
    if (roundtrip or manual) and a.seconds != 0:
        p.error('Operator-controlled power sessions omit --seconds')
    if a.central_v2 and a.run and not (roundtrip or manual) and not 0 < a.seconds <= 20:
        p.error('Central V2 powered float test requires --seconds in (0, 20]')
    if len(a.units)!=len(set(a.units)):p.error('Duplicate unit')
    if a.central_v2 and a.run and a.units != [1,2,3]:p.error('Central V2 powered sessions require --units 1 2 3')
    port = a.port
    if not port:
        device_id = 'Central_V2' if a.central_v2 else 'CANable'
        matches = sorted(Path('/dev/serial/by-id').glob(f'*{device_id}*'))
        if len(matches) != 1:
            p.error(f'Expected one {device_id} USB port, found {len(matches)}; select it with --port')
        port = str(matches[0])
    path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
    offsets,wheel_sign=load_alignment(a.alignment,a.units) if a.run else ([0.0]*3,[1]*3)
    headings=spin_headings(json.loads(Path(a.alignment).read_text())) if a.run else [90.0]*3
    drive_mode=DriveMode()
    blended_input = BlendedManualInput() if a.manual_blended else None
    feed=None;yawfb=None;odom_events=set()
    if a.odom_feedback and not a.central_v2:
        feed=OdomFeed(a.odom_port or str(next(Path('/dev/serial/by-id').glob('*Central_V2*'))));yawfb=YawFeedback(a.odom_yaw_sign)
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
                      right_wall_align_deg=a.right_wall_align_deg)
        if a.auto_position_right:
            limits.min_leg_m = .03       # LiDAR-measured sideways correction, 3-20 cm (ODOM is exact for slow moves)
            limits.overrun_m = .025
        plan = load_plan(a.auto_plan, limits)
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
                                          prepare_forward=not a.auto_position_right, alignment_only=a.auto_align_only)
        guard_sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);guard_sock.bind(('127.0.0.1',a.guard_udp));guard_sock.setblocking(False)
    def lidar_guard():
        while guard_sock is not None:
            try:guard_latest[0]=json.loads(guard_sock.recv(4096))
            except BlockingIOError:break
        return guard_latest[0]
    reader=PolledReader()
    limiter = HighSpeedLimiter(a.central_v2_wheel_rpm) if high_speed_manual else SpeedLimiter(initial_percent=50 if manual else 20)
    boot=next_boot();bridge=Bridge(boot)
    if blended_input:
        bridge.enable_blended()
    trace=TimingTrace() if a.timing_output else None
    console=AsyncWriter(sys.stdout,flush_each=True,ignore_broken_pipe=True)
    def emit_line(text,flush=True):console.write(text+'\n')
    emit=trace.wrap('status_print',emit_line) if trace else emit_line
    sleep=trace.wrap('loop_sleep',time.sleep) if trace else time.sleep
    if trace:
        reader.sample=trace.wrap('input_snapshot',reader.sample)
        bridge.policy=trace.wrap('input_policy',bridge.policy)
        bridge.parallel=trace.wrap('trajectory_compute',bridge.parallel)
    targets=[[0.0]*4 for _ in range(3)]
    if feed:feed.start()
    reader.start();started=time.monotonic();generation=0;sample=0;epoch=0;seq=0;prepared=0;armed=False;was_active=False;last_print=0;last_step=started;stopped_since=None;steering_started=False
    try:
        monitor_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if a.odom_monitor_udp else nullcontext()
        with session_log(path) as log_file, monitor_socket as odom_monitor:
            log=writer=SessionWriter(log_file)
            # Every decoded ODOM record (pose/counts/quality...) for offline localization analysis
            # (tools/linux/odom_leg_analysis.py). AsyncWriter is a thread-safe queue.
            if feed:feed.on_record=lambda r:writer.write(json.dumps(dict(odom_rec=r))+"\n")
            if trace:log=TimedLog(log,trace)
            def test_event(name, *, best_effort=False, **fields):
                line = json.dumps(dict(event=name, t=time.monotonic(), **fields))
                try:
                    log.write(line + '\n')
                except OSError:
                    if not best_effort:
                        raise
                try:
                    emit(line)
                except OSError:
                    if not best_effort:
                        raise
            try:
                link=Link(port,a.units,a.tag,log,central_v2=a.central_v2,odom_counts=a.odom_counts)
            except BaseException as error:
                try:
                    if not isinstance(error, KeyboardInterrupt):
                        test_event('rc_fault', best_effort=True,
                                   **fault_fields(error, phase='open_transport', central_v2=a.central_v2))
                finally:
                    finish_resources(writer.close)
                raise
            if a.central_v2:
                feed=link.bus
                def record_status(row, at):
                    log.write(json.dumps(dict(t=at, central_status=row)) + '\n')
                feed.on_status = record_status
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
            if point_trial:
                point_trial.event = test_event
            if float_profile:
                float_profile.event = test_event
                test_event('float_profile', spec=a.float_profile, steps=float_profile.steps,
                           wheel_cap_rpm=a.central_v2_wheel_rpm)
            if auto_straight:
                auto_straight.event=test_event
                test_event('auto_plan', path=a.auto_plan, plan=auto_straight.plan, front_stop_m=a.front_stop_m,
                           guard_udp=a.guard_udp, control_sha256=controller_fingerprint(), drive_tag=a.tag,
                           wheel_cap_rpm=a.central_v2_wheel_rpm, leg_timeout_margin_s=a.auto_leg_timeout_margin_s, wall_approach_m=a.wall_approach_m,
                           outbound_only=a.auto_stop_after_out, alignment_only=a.auto_align_only)
            auto_test_fault = False
            phase = 'startup'
            last_snapshot = None
            power_seen = False
            try:
                if trace:trace.instrument_link(link)
                if operator_session:
                    deadline = time.monotonic() + 5
                    stationary_at = None
                    stationary_generation = None
                    while time.monotonic() < deadline:
                        link.poll(.005)
                        tick = time.monotonic()
                        last_snapshot = reader.snapshot()
                        if last_snapshot.circle:
                            raise RuntimeError('DualSense Circle pressed')
                        pose = feed.latest(tick)
                        if pose and abs(pose.yaw_rate_degps)<2 and math.hypot(pose.vx_mps,pose.vy_mps)<.005:
                            if stationary_at is None or stationary_generation != pose.generation:
                                stationary_at = tick
                                stationary_generation = pose.generation
                            elif tick-stationary_at>=2.5:
                                pose_generation = pose.generation
                                break
                        else:
                            stationary_at = None
                    else:
                        raise DriveFault('odom_startup', 'No 2.5 second stationary ODOM start window')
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
                    phase = 'waiting_to_power'
                    deadline = (time.monotonic() + 150 if point_trial else
                                None if roundtrip or manual else time.monotonic() + (60 if straight else 3))
                    waiting_at = time.monotonic()
                    options_start = OptionsStart()
                    point_ready = False
                    while deadline is None or time.monotonic()<deadline:
                        link.poll(.002)
                        snapshot, input_generation = reader.sample()
                        last_snapshot = snapshot
                        now = time.monotonic()
                        if operator_session and snapshot.circle:
                            raise RuntimeError('DualSense Circle pressed')
                        start_requested=options_start.update(snapshot, input_generation) if operator_session else not snapshot.options
                        if now - waiting_at >= STATUS_TIMEOUT_S and link.bus.safety_issue(now) == 'central_status_stale':
                            raise DriveFault('central_status_stale', 'Central V2 monitor status timed out before motor power')
                        if operator_session and start_requested and (
                                not snapshot.neutral or snapshot.deadman or not link.bus.safe(now) or
                                link.bus.status.get('motor_en') != 0):
                            test_event('rc_start_rejected', reason='Release Options and retry at neutral with power off',
                                       neutral=snapshot.neutral, deadman=snapshot.deadman,
                                       central_issue=link.bus.safety_issue(now))
                        if point_trial:
                            try:
                                observed = point_trial.require_start(now, feed.latest(now))
                            except ValueError as error:
                                if point_ready:
                                    test_event('point_goal_not_ready', reason=str(error))
                                point_ready = False
                                time.sleep(.005)
                                continue
                            ready = (fresh_input(snapshot) and snapshot.neutral and not snapshot.deadman
                                     and link.bus.safe(now) and link.bus.status.get('motor_en') == 0
                                     and link.healthy(motor_feedback=False))
                            if ready and not point_ready:
                                test_event('point_goal_waiting_for_options', pose=observed.pose, goal=point_trial.goal_xy)
                            point_ready = ready
                        if (fresh_input(snapshot) and snapshot.neutral and not snapshot.deadman and
                            start_requested and not snapshot.circle and
                            link.bus.safe(now) and link.bus.status.get("motor_en")==0):
                            if not link.healthy(motor_feedback=False):
                                if operator_session:
                                    raise DriveFault('drive_startup_feedback', 'Drive feedback or expected unit identity missing before motor power')
                                continue
                            auto_generation = input_generation
                            if operator_session:
                                pose=feed.latest(time.monotonic())
                                if (pose is None or pose.generation!=pose_generation or
                                        math.hypot(pose.vx_mps,pose.vy_mps)>=.005 or
                                        abs(pose.yaw_rate_degps)>=2):
                                    raise DriveFault('odom_startup', 'ODOM did not confirm a stationary start')
                            if auto:
                                check_auto_controller(snapshot, input_generation, auto_generation)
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
                        raise DriveFault('start_not_ready', 'Central V2, drive units or controller not ready for motor power')
                    started=time.monotonic()
                phase = 'awaiting_power' if a.central_v2 and a.run else 'monitoring'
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
                    link.poll(.002)
                    tick=time.monotonic();snap,input_generation=reader.sample();healthy=link.healthy()
                    last_snapshot = snap
                    if auto:
                        check_auto_controller(snap, input_generation, auto_generation)
                    if operator_session:
                        if manual and snap.circle:
                            test_event('manual_end', reason='DualSense Circle pressed')
                            break
                        if snap.circle:
                            if roundtrip:
                                test_event('straight_end', direction=straight, reason='DualSense Circle pressed')
                                break
                            raise RuntimeError('DualSense Circle pressed')
                        if input_generation!=auto_generation or not fresh_input(snap):
                            raise DriveFault('controller_input_lost', 'DualSense connection or fresh input lost')
                        pose=feed.latest(time.monotonic())
                        if pose is None or pose.generation!=pose_generation:
                            raise DriveFault('odom_feedback_lost', 'ODOM lost or changed generation')
                    if manual and not armed and tick - started > 5:
                        raise RuntimeError('Manual session did not arm within five seconds')
                    if point_trial:
                        trial_args = {}
                        if a.map_origin_return:
                            trial_args['wheels_stopped'] = healthy and all(
                                u in link.states and abs(link.states[u][1][8]) < 1000
                                and abs(link.states[u][1][7]) < 3000 for u in a.units)
                        snap = point_trial.apply(tick, snap, armed, initial_steering.done, pose, **trial_args)
                        if snap == 'done':
                            break
                        limiter.set_full()
                    if float_profile:
                        # Operator snapshot -> scripted R1/sticks after arming; FloatStop on any doubt.
                        snap = float_profile.apply(tick, snap, armed, initial_steering.done, pose)
                        if snap == 'done':
                            test_event('manual_end', reason='float profile completed')
                            break
                        limiter.set_full()       # steps are validated against the session cap (incl. high-speed levels)
                    estop_ok=True
                    if a.central_v2:
                        tick=time.monotonic()
                        issue=link.bus.safety_issue(tick)
                        estop_ok=issue is None
                        motor_en=bool(link.bus.status and link.bus.status.get("motor_en")==1)
                        if auto_straight and link.bus.status and "led_fresh" in link.bus.status:
                            led_status = (link.bus.status["led_fresh"], link.bus.status["led_display"])
                            if led_status != last_led_status:
                                test_event('auto_led_status', fresh=led_status[0], display=led_status[1])
                                last_led_status = led_status
                        power_seen=power_seen or motor_en
                        healthy=healthy and motor_en
                        if a.run:
                            if issue:
                                raise DriveFault(issue, f'Central V2 safety status: {issue}')
                            if not fresh_input(snap) or input_generation != auto_generation:
                                raise DriveFault('controller_input_lost', 'DualSense connection or fresh input lost')
                            if not motor_en and (power_seen or tick - started >= 1.2):
                                raise DriveFault('central_motor_power', 'Central V2 motor power was lost or did not start')
                            if motor_en:
                                phase = 'armed' if armed else 'powered'
                    old_percent=limiter.percent;speed_scale=limiter.update(snap.connected,snap.dpad_x)
                    if manual:
                        speed_scale = limiter.wheel_limit_rpm(a.central_v2_wheel_rpm) / WHEEL_MAX_RPM
                    elif a.central_v2:
                        speed_scale = min(speed_scale, a.central_v2_wheel_rpm / WHEEL_MAX_RPM)
                    wheel_limit_rpm = WHEEL_MAX_RPM * speed_scale
                    spin_cap = manual_spin_limit_rpm(wheel_limit_rpm) if manual and not blended_input else wheel_limit_rpm
                    if map_turn_rpm is not None:
                        spin_cap = min(spin_cap, map_turn_rpm)
                    if limiter.percent!=old_percent:
                        event=dict(event="speed_limit",percent=limiter.percent,wheel_limit_rpm=round(WHEEL_MAX_RPM*speed_scale))
                        if manual:
                            event["spin_limit_rpm"] = spin_cap
                        emit(json.dumps(event),flush=True);log.write(json.dumps(event)+"\n")
                    if input_generation!=generation:
                        generation=input_generation;bridge.lib.rc_rebind(bridge.context)
                    age=round(snap.sample_age_ms) if snap.sample_age_ms is not None else 0xffffffff
                    sample=snap.sample_sequence
                    new_policy_sample=sample!=policy_sample
                    stationary=healthy and all(abs(link.states[u][1][8])<1000 and abs(link.states[u][1][7])<3000 for u in a.units)
                    if operator_session:
                        if (armed or was_active) and not healthy:
                            raise DriveFault('drive_feedback_lost', 'Drive feedback lost during operator session')
                        stationary = stationary and abs(pose.yaw_rate_degps)<2 and math.hypot(pose.vx_mps,pose.vy_mps)<.005
                    if auto:
                        pose = feed.latest(tick)
                        if pose is None or yawfb.status()['sign_failed']:
                            raise RuntimeError('ODOM lost or rotation direction mismatch')
                        if auto.options_sent and not healthy:
                            raise DriveFault('drive_feedback_lost', 'Drive feedback lost during automatic trial')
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
                        if not healthy:
                            raise DriveFault('drive_feedback_lost', 'Drive feedback lost during active control')
                        feedback=[link.states[u][1][6]/1000-offsets[u-1] if u in link.states else 0 for u in (1,2,3)]+[link.states[u][1][8]/1000*wheel_sign[u-1] if u in link.states else 0 for u in (1,2,3)]
                        pending_permission = [u for u in a.units if not ((r:=link.ack(u,boot,epoch)) and r[4]&3==3)]
                        all_permitted = not pending_permission
                        if armed and not all_permitted:
                            raise DriveFault('drive_permission_lost', 'Drive unit output permission lost', units=pending_permission)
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
                        mode='spin' if wall_motion == 'spin' else 'parallel' if straight or top_speed or prepare_steer or blended_input else drive_mode.update(snap.left_x,snap.right_x,snap.right_y,feedback[3:]+[row[3] for row in targets],tick)
                        if blended_input and not prepare_steer:
                            mode = 'blend'
                        if a.map_origin_return and not prepare_steer:
                            mode = point_trial.drive_mode
                        if mode!=last_command_mode:
                            last_command_mode=mode
                            event=dict(event='drive_mode',mode=mode);emit(json.dumps(event));log.write(json.dumps(event)+"\n")
                        go=bits&4 and tracking and not prepare_steer
                        if ab_phase is not None and (ab_phase=='done' or ab_cut or mode!='spin' or snap.right_x>=0):
                            go=False
                            tracking=False
                        log.write(json.dumps(dict(t=tick,input=dict(lx=round(snap.left_x,3),rx=round(snap.right_x,3),ry=round(snap.right_y,3),deadman=bool(snap.deadman)),mode=mode,pending=drive_mode.pending))+"\n")
                        dt=min(.03,max(.001,tick-last_step))
                        if not operator_session:
                            pose=feed.latest(tick) if feed else None
                        slowest=min(abs(feedback[2+u]) for u in a.units)
                        if mode == 'blend':
                            wheel, requested_yaw = blended_input.update(snap, go, wheel_limit_rpm, spin_cap, dt)
                            angle = -snap.left_x * 90.0
                            if requested_yaw or snap.right_x or angle or not go:
                                yawfb.hold_release()
                                yaw_rpm = requested_yaw
                                if a.central_v2_spin_feedback:
                                    yawfb.sign_update(tick, requested_yaw, slowest, pose)
                                    yaw_rpm = yawfb.spin(dt, requested_yaw, slowest, pose)
                                    yaw_rpm = max(-spin_cap, min(spin_cap, yaw_rpm))
                            else:
                                yaw_rpm = yawfb.hold(tick, dt, wheel, pose)
                                if yawfb.status()['hold_disabled']:
                                    raise RuntimeError('Straight heading diverged by 10 degrees')
                            if not tracking or (go and angle and not (wheel or yaw_rpm)):
                                targets = bridge.parallel(0.0, angle, tracking, a.units, feedback, dt)
                            else:
                                targets = bridge.blended(wheel, angle, yaw_rpm, wheel_limit_rpm,
                                                         headings, feedback, dt)
                            targets = limit_wheel_targets(targets, wheel_limit_rpm)
                            log.write(json.dumps(dict(t=tick, blend=dict(travel_rpm=wheel,
                                requested_yaw_rpm=requested_yaw, applied_yaw_rpm=yaw_rpm,
                                steer_deg=angle))) + "\n")
                        elif mode=='spin':
                            if travel_ramp:
                                travel_ramp.reset()
                            spin_rpm=spin_reference_rpm(
                                snap.right_x,spin_cap,central_v2=a.central_v2
                            ) if go and drive_mode.pending != 'parallel' else 0.0  # small Y ignored while spinning
                            if wall_motion == 'spin':
                                spin_rpm = math.copysign(auto_rpm, snap.right_x) if go and auto_rpm else 0.0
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
                        else:
                            # While a spin request is pending, do not travel on the Y component.
                            wheel=-snap.right_y*WHEEL_MAX_RPM*speed_scale if go and drive_mode.pending!='spin' else 0.0
                            angle=-snap.left_x*90.0
                            if travel_ramp:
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
                                hold_travel = 0.0 if manual and angle != 0.0 else wheel
                                if manual and angle != 0.0:
                                    yawfb.hold_release()
                                if wall_motion in ('left', 'right'):
                                    yawfb.hold_release()
                                course = auto_straight.course if auto_straight else None
                                hold_pose, hold_target = pose, None
                                if pose is not None and course is not None and course.origin is not None:
                                    hold_pose = dataclasses.replace(pose, yaw_deg=pose.yaw_deg + course.yaw_bias_deg)
                                    hold_target = course.origin[2]
                                yaw_rpm=0.0 if a.auto_position_right or wall_motion in ('left', 'right') else yawfb.hold(
                                    tick,dt,hold_travel,hold_pose,target_deg=hold_target)
                                if operator_session and yawfb.status()['hold_disabled']:
                                    raise RuntimeError('Straight heading diverged by 10 degrees')
                                if operator_session:
                                    yawfb.hold_last.update(reference_rpm=wheel, applied_yaw_rpm=yaw_rpm,
                                                           lateral_steer_deg=angle if not a.auto_position_right else 0.0)
                                    if hold_target is not None:
                                        yawfb.hold_last.update(course_yaw_deg=hold_target,
                                                               course_yaw_bias_deg=course.yaw_bias_deg,
                                                               course_lateral_m=course.offset(pose)[1])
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
                                                      ab_phase=ab_phase,yaw=st,hold=yawfb.hold_last if mode!='spin' else None,spin=yawfb.spin_last if mode=='spin' else None))+"\n")
                        if high_speed_manual:
                            targets = limit_wheel_targets(targets, spin_cap if mode == "spin" else WHEEL_MAX_RPM * speed_scale)
                        if auto_straight or point_trial:
                            targets = limit_wheel_targets(targets, spin_cap if point_trial and mode == 'spin'
                                                         else a.central_v2_wheel_rpm)
                        tapered_back = (auto_straight and auto_straight.phase == 'back'
                                        and auto_straight.return_speed and (fast_return or not a.auto_return_log))
                        if tapered_back and auto_rpm > 0:
                            targets = limit_wheel_targets(targets, auto_rpm)
                        wire_targets=[[row[0]+offsets[i],row[1],row[2],
                                       0.0 if wall_motion == 'forward_setup' else row[3]*wheel_sign[i]]
                                      for i,row in enumerate(targets)]
                        if a.central_v2 and a.run:
                            latest_snapshot, latest_generation = reader.sample()
                            if (not fresh_input(latest_snapshot) or latest_generation != auto_generation or
                                    (time.monotonic() - tick) * 1000 + last_snapshot.sample_age_ms >= 100):
                                last_snapshot = latest_snapshot
                                raise DriveFault('controller_input_lost', 'DualSense sample expired before drive cycle')
                            if latest_snapshot.circle:
                                if manual or roundtrip:
                                    test_event('manual_end' if manual else 'straight_end', reason='DualSense Circle pressed')
                                    break
                                raise DriveFault('controller_stop', 'DualSense Circle pressed before drive cycle')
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
                        emit(json.dumps(dict(mode='run' if a.run else 'monitor',control=('blended' if blended_input else 'parallel_steer+spin')+('+odom' if feed else ''),odom_fresh=None if not feed else feed.latest(tick) is not None,yaw_sign=yawfb.status()['effective_sign'] if yawfb else None,drive_mode=last_command_mode if blended_input else drive_mode.mode,connected=snap.connected,transport=snap.transport,drive_transport='central-v2-usb' if a.central_v2 else 'canable-slcan',input_age_ms=age,neutral=snap.neutral,healthy=healthy,state=state,reason=reason,epoch=epoch,units=a.units,armed=armed,limiter_percent=limiter.percent,wheel_limit_rpm=round(WHEEL_MAX_RPM*speed_scale))),flush=True);last_print=tick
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
                if auto_test_fault:
                    test_event('rc_fault', best_effort=True,
                               **fault_fields(error, link, snapshot=last_snapshot, phase=phase, motor_feedback=power_seen))
                if manual:
                    test_event('manual_end', best_effort=True, reason=str(error) or type(error).__name__)
                if auto:
                    test_event('spin_auto_stop', best_effort=True, reason=str(error) or type(error).__name__)
                if straight:
                    test_event('straight_end', best_effort=True, direction=straight, reason=str(error) or type(error).__name__)
                raise
            finally:
                primary_error = sys.exc_info()[1]
                try:
                    if a.run:
                        try:
                            status = link.bus.status if (auto_straight or manual) else None
                            if status and status.get("led_test_result_capable"):
                                try:
                                    link.bus.command("test-fault" if auto_test_fault else "test-end")
                                except (OSError, RuntimeError) as exc:
                                    test_event('auto_led_result_tx_failed', best_effort=True, reason=str(exc))
                        finally:
                            link.stop()
                finally:
                    try:
                        stopped = None
                        try:
                            stopped = link.bus.shutdown(confirm=True) if a.central_v2 else link.bus.shutdown()
                        except Exception as exc:
                            test_event('rc_stop_unconfirmed', best_effort=True, reason=str(exc),
                                       primary_error=None if primary_error is None else str(primary_error))
                            if primary_error is None or isinstance(primary_error, KeyboardInterrupt):
                                raise
                        if stopped is not None:
                            test_event('rc_stop_confirmed', best_effort=primary_error is not None,
                                       port=stopped['port'], motor_en=stopped['motor_en'])
                        if (straight or point_trial) and primary_error is None:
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
                        def finish_odom_monitor_log():
                            if odom_monitor is not None:
                                writer.write(json.dumps(dict(event='odom_monitor_end', dropped=dropped_mirror)) + "\n")
                        def close_session_writer():
                            try:
                                writer.close()
                            except LogStorageError as error:
                                if primary_error is None or isinstance(primary_error, KeyboardInterrupt):
                                    test_event('rc_fault', best_effort=True, **fault_fields(error, phase='close_log'))
                                raise
                        finish_resources(finish_odom_monitor_log, close_session_writer)
    finally:
        closers = [reader.stop, bridge.close, console.close]
        if feed and not a.central_v2:closers.append(feed.stop)
        if yawfb:closers.append(yawfb.close)
        if guard_sock:closers.append(guard_sock.close)
        if point_trial:closers.append(point_trial.close)
        if trace:closers.append(lambda: trace.save(a.timing_output))
        finish_resources(*closers)

def run_cli(*, central_v2_default=False):
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    try:main(central_v2_default=central_v2_default)
    except KeyboardInterrupt:pass


if __name__=='__main__':
    run_cli()
