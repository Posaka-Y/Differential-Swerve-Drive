import ctypes as ct
import json
import math
import runpy
from contextlib import redirect_stderr
import collections
import io
import time
import struct
import can
from unittest.mock import patch
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).parent))
from canable_rc import Bridge,Link,frame,STATE,SpeedLimiter,WHEEL_MAX_RPM,LINEAR_MAX_MPS,ParallelMapper,ApplyWatch,BufferedSlcanBus,load_alignment,front_posture,spin_headings,spin_reference_rpm,DriveMode,decode_can_health
from evdev import ecodes
from dataclasses import replace
from canable_rc import AutomaticSpinInput, BlendedManualInput, HighSpeedLimiter, StartSteeringAlignment, StraightTravelRamp, TopSpeedRun, check_auto_controller, high_speed_parallel_input, limit_wheel_targets, manual_spin_limit_rpm


class RunnerEntryTest(unittest.TestCase):
    def test_entry_points_select_the_expected_usb_device(self):
        for script, extra, device in (
            ('drive_rc.py', [], 'Central_V2'),
            ('canable_rc.py', [], 'CANable'),
            ('canable_rc.py', ['--central-v2'], 'Central_V2'),
        ):
            with self.subTest(script=script, extra=extra):
                path = Path(__file__).with_name(script)
                args = [str(path), '--tag', 'dffe3202', '--output', 'unused.jsonl', *extra]
                errors = io.StringIO()
                with patch.object(sys, 'argv', args), patch('signal.signal'), \
                     patch.object(Path, 'glob', return_value=[]) as ports, redirect_stderr(errors), \
                     self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(str(path), run_name='__main__')
                self.assertEqual(stopped.exception.code, 2)
                ports.assert_called_once_with(f'*{device}*')
                self.assertIn(f'Expected one {device} USB port', errors.getvalue())


class AutomaticSpinInputTest(unittest.TestCase):
 def test_uses_controller_policy_and_releases_between_trials(self):
  neutral = replace(ParallelMapper().snapshot(), connected=True, neutral=True, sample_age_ms=0)
  auto = AutomaticSpinInput()
  def sample(tick, *, ready=True, armed=False, phase='A', cut=False, rotating=False):
   return auto.update(neutral, tick, ready=ready, armed=armed, phase=phase, cut=cut, rotating=rotating)
  self.assertEqual(sample(0, ready=False), neutral)
  self.assertTrue(sample(1).options)
  self.assertEqual(sample(1.1), neutral)
  self.assertTrue(sample(2, armed=True).deadman)
  self.assertTrue(sample(2.1, armed=True).neutral)
  self.assertEqual(sample(2.2, armed=True).right_x, -1)
  self.assertEqual(sample(3.8, armed=True, cut=True, rotating=True), neutral)
  self.assertTrue(sample(6, armed=True, phase='B').neutral)
  self.assertEqual(sample(6.2, armed=True, phase='B').right_x, -1)
  with self.assertRaisesRegex(RuntimeError, 'Trial B'):
   sample(10, armed=True, phase='B')
 def test_circle_and_controller_loss_are_terminal(self):
  neutral = replace(ParallelMapper().snapshot(), connected=True, neutral=True, sample_age_ms=0)
  check_auto_controller(neutral, 1, 1)
  with self.assertRaisesRegex(RuntimeError, 'Circle'):
   check_auto_controller(replace(neutral, circle=True), 1, 1)
  with self.assertRaisesRegex(RuntimeError, 'fresh input lost'):
   check_auto_controller(neutral, 2, 1)
  with self.assertRaisesRegex(RuntimeError, 'fresh input lost'):
   check_auto_controller(replace(neutral, sample_age_ms=100), 1, 1)

class BlendedManualTest(unittest.TestCase):
    def test_stick_sweep_keeps_both_components_then_clears_on_release(self):
        command = BlendedManualInput()
        stick = SimpleNamespace(right_x=0.0, right_y=-1.0)
        for _ in range(20):
            travel, yaw = command.update(stick, True, 30.0, 30.0, .01)
        self.assertEqual((travel, yaw), (30.0, 0.0))
        stick.right_x, stick.right_y = .7, -.7
        travel, yaw = command.update(stick, True, 30.0, 30.0, .01)
        self.assertEqual(travel, 26.0)
        self.assertAlmostEqual(yaw, 1.8)
        self.assertEqual(command.update(stick, False, 30.0, 30.0, .01), (0.0, 0.0))
        self.assertAlmostEqual(command.update(stick, True, 15.0, 15.0, .01)[0], 4.0)
        stick.right_x = stick.right_y = 0.0
        self.assertEqual(command.update(stick, True, 15.0, 15.0, .01), (0.0, 0.0))

    def test_bridge_sweeps_through_curve_without_all_wheels_stopping(self):
        bridge = Bridge(77)
        self.addCleanup(bridge.close)
        bridge.enable_blended()
        bridge.seed([0.0] * 3)
        headings = [330.0, 210.0, 90.0]
        feedback = [0.0] * 6

        phases = [(24.0, 0.0)] * 100
        phases += [(24.0 * (1 - i / 100), 24.0 * i / 100) for i in range(1, 101)]
        phases += [(0.0, 24.0)] * 100
        phases += [(24.0 * i / 100, 24.0 * (1 - i / 100)) for i in range(1, 101)]
        for i, (travel, yaw) in enumerate(phases):
            rows = bridge.blended(travel, 0.0, yaw, 30.0, headings, feedback, .01)
            for angle, rate, accel, wheel in rows:
                self.assertLessEqual(abs(wheel), 30.0)
                self.assertLessEqual(abs(rate), 270.01)
                self.assertLessEqual(abs(accel), 1440.01)
            if i >= 100:
                self.assertGreater(max(abs(row[3]) for row in rows), 5.0)
            if i == 299:
                for row, tangent in zip(rows, headings):
                    heading = row[0] + (180 if row[3] < 0 else 0)
                    self.assertAlmostEqual(math.remainder(heading - tangent, 360), 0.0, delta=.1)
                    self.assertAlmostEqual(abs(row[3]), 24.0, delta=.1)
            feedback = [row[0] for row in rows] + [row[3] for row in rows]

        for _ in range(10):
            rows = bridge.blended(0.0, 0.0, 0.0, 30.0, headings, feedback, .01)
            feedback = [row[0] for row in rows] + [row[3] for row in rows]
        self.assertEqual(feedback[3:], [0.0] * 3)


    def test_600_rpm_limit_applies_to_spin_and_combined_wheel_vectors(self):
        bridge = Bridge(77)
        self.addCleanup(bridge.close)
        bridge.enable_blended()
        bridge.seed([0.0] * 3)
        headings = [330.0, 210.0, 90.0]
        feedback = [0.0] * 6

        for travel, expected_peak in [(0.0, 600.0), (600.0, 600.0)]:
            for _ in range(300):
                rows = bridge.blended(travel, 0.0, 600.0, 600.0, headings, feedback, .01)
                self.assertLessEqual(max(abs(row[3]) for row in rows), 600.01)
                feedback = [row[0] for row in rows] + [row[3] for row in rows]
            self.assertAlmostEqual(max(abs(row[3]) for row in rows), expected_peak, delta=.1)
            if not travel:
                for row in rows:
                    self.assertAlmostEqual(abs(row[3]), 600.0, delta=.1)



class RcTest(unittest.TestCase):
 def setUp(self):self.b=Bridge(77)
 def tearDown(self):self.b.close()
 def sample(self,t,buttons=17,prepared=0,health=63):return self.b.policy(t,t+1,0,buttons,health,prepared)
 def test_options_release_then_neutral_and_deadman(self):
  self.assertFalse(self.sample(0,19)[0]&8) # held at connection
  self.sample(20,17);self.assertTrue(self.sample(40,19)[0]&8)
  self.assertEqual(self.sample(60,17,1)[2],1) # STARTING
  self.sample(80,17,1)
  self.assertEqual(self.sample(100,17,1)[2],2) # READY
  self.assertFalse(self.sample(120,9,1)[0]&4) # R1 deflected, no neutral yet
  self.sample(140,25,1)
  self.assertTrue(self.sample(160,9,1)[0]&4)
  self.assertEqual(self.sample(180,13,1,health=31)[2],4) # circle -> STOPPING
  self.assertFalse(self.sample(200,27,1,health=31)[0]&4)
 def test_input_deadline_and_node_loss(self):
  self.sample(0);self.sample(20,19);self.sample(40,17,1);self.sample(60,17,1);self.sample(80,17,1)
  self.assertEqual(self.b.policy(230,81,0,17,31,1)[2],4) # same sample seq ages out at150
  self.assertEqual(self.sample(240,17,1,health=13)[2],5) # drive fault overrides stop
 def test_options_requires_a_fresh_sample(self):
  self.b.policy(10,1,0,17,63,0)
  self.assertFalse(self.b.policy(11,1,0,19,63,0)[0]&8)
  self.assertTrue(self.b.policy(20,2,0,19,63,0)[0]&8)
 def test_geometry_finite_and_neutral_holds_last_reference(self):
  self.b.seed([2,-176,5]);feedback=[2,-176,5,0,0,0]
  out=self.b.targets((.1,0,0),feedback,.02)
  self.assertTrue(all(-120<=row[3]<=120 for row in out))
  held=self.b.targets((0,0,0),feedback,.02)
  for i in range(3):self.assertAlmostEqual(out[i][0],held[i][0],places=5)
 def test_full_speed_reaches_motor_envelope(self):
  self.b.seed([0,0,0]);feedback=[0]*6
  for _ in range(300):
   out=self.b.targets((LINEAR_MAX_MPS,0,0),feedback,.02)
   feedback=[row[0] for row in out]+[row[3] for row in out]
  for row in out:
   self.assertGreater(row[3],1300)
   self.assertLessEqual(row[3],WHEEL_MAX_RPM+.01)
 def test_manual_alignment_requires_neutral_r1_and_settled_steering(self):
  align = StartSteeringAlignment()
  self.assertFalse(align.update(0, [0, 0, 10], deadman=True, neutral=False))
  self.assertTrue(align.update(.1, [0, 0, 10], deadman=True, neutral=True))
  self.assertTrue(align.update(.2, [0, 1, 357], deadman=True, neutral=False))
  self.assertFalse(align.done)
  self.assertFalse(align.update(.3, [0, 1, 3], deadman=False, neutral=True))
  self.assertTrue(align.update(.4, [0, 1, 3], deadman=True, neutral=True))
  self.assertTrue(align.update(.56, [0, 1, 3], deadman=True, neutral=True))
  self.assertTrue(align.done)

 def test_top_speed_separates_a_spike_from_sustained_speed(self):
  from types import SimpleNamespace
  run = TopSpeedRun()
  for tick, speed in enumerate([0, 2, 2, 2, 3, 2, 2, 2]):
   run.observe(tick * .125, SimpleNamespace(vx_mps=speed, vy_mps=0))
  released = SimpleNamespace(x_mm=1000, y_mm=20, vx_mps=2, vy_mps=0)
  run.release = (1.0, released)
  stopped = SimpleNamespace(x_mm=1500, y_mm=20, vx_mps=0, vy_mps=0)
  self.assertEqual(run.summary(1.75, stopped), dict(peak_mps=3, sustained_0_5s_mps=2,
                    release_mps=2, release_to_stop_m=.5, release_to_stop_s=.75))

 def test_straight_travel_waits_for_steering_then_ramps_in_both_directions(self):
  ramp = StraightTravelRamp()
  self.assertEqual(ramp.update(0, .02, 600, [-30, 30, 90]), 0)
  self.assertEqual(ramp.update(.4, .02, 600, [0, 0, 0]), 0)
  self.assertEqual(ramp.update(.56, .02, 600, [0, 0, 0]), 8)
  self.assertEqual(ramp.update(.58, .02, 600, [0, 0, 0]), 16)
  self.assertEqual(ramp.update(.60, .02, 8, [0, 0, 0]), 8)
  self.assertEqual(ramp.update(.62, .02, -600, [0, 0, 90]), 0)
  self.assertEqual(ramp.update(.64, .02, -600, [0, 0, 0]), 0)
  self.assertEqual(ramp.update(.80, .02, -600, [0, 0, 0]), -8)
  self.assertEqual(ramp.update(.82, .02, -600, [0, 0, 0]), -16)
  self.assertTrue(ramp.alignment.done)
  self.assertEqual(ramp.update(.84, .02, 0, [0, 0, 0]), 0)
  self.assertFalse(ramp.alignment.done)

 def test_straightening_from_angled_travel_keeps_speed_until_aligned(self):
  ramp = StraightTravelRamp()
  ramp.follow(500)
  # Steering still turning back to straight: hold 500 rpm instead of cutting to zero.
  self.assertEqual(ramp.update(0, .02, 600, [20, 20, 20]), 500)
  self.assertEqual(ramp.update(.02, .02, 300, [10, 10, 10]), 300)
  self.assertEqual(ramp.update(.04, .02, 600, [0, 0, 0]), 300)
  self.assertEqual(ramp.update(.20, .02, 600, [0, 0, 0]), 308)
  # Reversing while angled still restarts from zero after alignment.
  ramp.follow(400)
  self.assertEqual(ramp.update(.22, .02, -400, [0, 0, 0]), 0)
  ramp.follow(0)
  self.assertEqual(ramp.wheel_rpm, 0)

 def test_high_speed_steering_waits_for_drive_and_measurement_to_slow(self):
  fast = [[0, 0, 0, 700]] * 3
  slow = [[0, 0, 0, 590]] * 3
  self.assertEqual(high_speed_parallel_input(950, 0, [800]*3, fast), (950, 0))
  self.assertEqual(high_speed_parallel_input(950, -20, [599]*3, fast), (600, 0))
  self.assertEqual(high_speed_parallel_input(950, -20, [605]*3, slow), (600, 0))
  self.assertEqual(high_speed_parallel_input(950, -20, [590]*3, slow), (600, -20))
  self.assertEqual(high_speed_parallel_input(-950, 0, [590]*3, slow), (-600, 0))

 def test_high_speed_limit_requires_steps_and_preserves_wheel_ratios(self):
  limiter = HighSpeedLimiter()
  self.assertEqual(limiter.wheel_limit_rpm(600), 15)
  self.assertEqual(manual_spin_limit_rpm(limiter.wheel_limit_rpm(600)), 15)
  for expected in limiter.levels[1:]:
   limiter.update(True, 0)
   limiter.update(True, 1)
   self.assertEqual(limiter.wheel_limit_rpm(600), expected)
   self.assertLessEqual(limiter.wheel_limit_rpm(120), 120)
   self.assertEqual(manual_spin_limit_rpm(limiter.wheel_limit_rpm(600)), min(expected, 90))
  self.assertEqual(limiter.wheel_limit_rpm(600), 600)
  expanded = HighSpeedLimiter(1200)
  for expected in expanded.levels[1:]:
   expanded.update(True, 0)
   expanded.update(True, 1)
   self.assertEqual(expanded.wheel_limit_rpm(1200), expected)
  self.assertEqual(expanded.wheel_limit_rpm(1200), 1200)
  targets = [[0, 0, 0, 720], [5, 0, 0, -360], [0, 0, 0, 0]]
  self.assertEqual(limit_wheel_targets(targets, 600), [[0, 0, 0, 600], [5, 0, 0, -300], [0, 0, 0, 0]])

 def test_profile_set_full_reaches_session_cap(self):
  limiter = HighSpeedLimiter(60)
  self.assertEqual(limiter.wheel_limit_rpm(60), 15)
  limiter.set_full()
  self.assertEqual((limiter.wheel_limit_rpm(60), limiter.update(True, 0)), (60, 1.0))
  slow = SpeedLimiter(initial_percent=50)
  slow.set_full()
  self.assertEqual(slow.wheel_limit_rpm(40), 40)

 def test_manual_dpad_changes_real_travel_and_spin_limit(self):
  s = SpeedLimiter(initial_percent=50)
  self.assertEqual(s.wheel_limit_rpm(20), 10)
  s.update(True, 0)
  s.update(True, 1)
  self.assertEqual(s.wheel_limit_rpm(20), 12)
  self.assertEqual(spin_reference_rpm(-1, s.wheel_limit_rpm(20), central_v2=True), -12)
  s.update(True, 0)
  s.update(True, -1)
  self.assertEqual(s.wheel_limit_rpm(20), 10)

 def test_dpad_steps_require_release_and_bound_both_ends(self):
  # D-pad right (+1) raises, left (-1) lowers.
  s=SpeedLimiter();self.assertEqual(s.update(True,1),.2)
  s.update(True,0);self.assertAlmostEqual(s.update(True,1),.3)
  self.assertAlmostEqual(s.update(True,1),.3)
  for _ in range(20):s.update(True,0);s.update(True,1)
  self.assertEqual(s.percent,100)
  for _ in range(20):s.update(True,0);s.update(True,-1)
  self.assertEqual(s.percent,10)
  s.update(False,0);s.update(True,1);self.assertEqual(s.percent,10)
 def test_starting_deadline_does_not_extend_on_neutral_samples(self):
  self.sample(0);self.sample(20,19);self.sample(40,17,1)
  # Repeated zero samples/permission retries must not prolong STARTING.
  for t in range(60,2020,20):
   out=self.sample(t,17,1,health=15)
   self.assertFalse(out[0]&2)
  self.assertEqual(self.sample(2020,17,1,health=15)[2],0)
 def test_parallel_same_angle_speed_and_reverse_without_flips(self):
  self.b.seed([2,-176,5]);feedback=[2,-176,5,0,0,0]
  for _ in range(500):
   out=self.b.parallel(200,30,True,[1,2,3],feedback,.02)
   feedback=[row[0] for row in out]+[row[3] for row in out]
  for row in out:
   self.assertAlmostEqual(row[0]%360,30,places=3)
   self.assertAlmostEqual(row[3],200,places=3)
  for _ in range(100):
   out=self.b.parallel(-200,30,True,[1,2,3],feedback,.02)
   feedback=[row[0] for row in out]+[row[3] for row in out]
  for row in out:
   self.assertAlmostEqual(row[0]%360,30,places=3)
   self.assertAlmostEqual(row[3],-200,places=3)
 def test_parallel_release_holds_reference(self):
  self.b.seed([0,0,0]);feedback=[0]*6
  moving=self.b.parallel(0,90,True,[3],feedback,.02)
  held=self.b.parallel(0,0,False,[3],feedback,.02)
  self.assertAlmostEqual(moving[2][0],held[2][0],places=6)
 def test_parallel_mapper_uses_left_x_right_x_right_y_only(self):
  m=ParallelMapper();m.set_connected(True)
  m.update_axis(ecodes.ABS_Y,0)                       # left Y stays unused
  self.assertTrue(m.snapshot().neutral)
  m.update_axis(ecodes.ABS_RX,255)                    # right X = in-place spin (2026-11-16)
  self.assertFalse(m.snapshot().neutral);self.assertEqual(m.snapshot().right_x,1)
  m.update_axis(ecodes.ABS_RX,128);self.assertTrue(m.snapshot().neutral)
  m.update_axis(ecodes.ABS_RY,0)
  self.assertFalse(m.snapshot().neutral);self.assertEqual(m.snapshot().right_y,-1)
  m.update_axis(ecodes.ABS_X,255)
  self.assertEqual(m.snapshot().left_x,1)
  self.assertEqual(m.snapshot().right_y,-1)
 def test_apply_watch_tolerates_gaps_and_stops_on_stall(self):
  w=ApplyWatch()
  for k in range(1,20):w.record_sent(k,k*.01)
  w.confirm(1,18);w.confirm(2,17);w.confirm(3,19)
  w.check([1,2,3],.19)            # small lag, nothing older than 150ms unapplied
  w=ApplyWatch()
  for k in range(1,30):w.record_sent(k,k*.01)
  w.confirm(1,29);w.confirm(2,29);w.confirm(3,3)   # ID3 stuck at seq3
  w.check([1,2,3],.15)            # seq4 sent at .04 -> .11ms old: still tolerated
  with self.assertRaises(RuntimeError):w.check([1,2,3],.20)
  w.check([1,2],.20)              # only selected units are judged
 def test_buffered_slcan_handles_split_and_batched_usb_lines(self):
  class Serial:
   def __init__(self):self.chunks=[b'b42',b'10\rb4220\r']
   @property
   def in_waiting(self):return len(self.chunks[0]) if self.chunks else 0
   def read(self,n):return self.chunks.pop(0) if self.chunks else b''
  bus=object.__new__(BufferedSlcanBus);bus._is_shutdown=True
  bus._buffer=bytearray();bus.serialPortOrig=Serial()
  self.assertEqual(bus._read(.01),'b4210\r')
  self.assertEqual(bus._read(.01),'b4220\r')
  self.assertIsNone(bus._read(0))
 def test_streaming_cycle_never_waits_and_survives_lost_frames(self):
  class Bus:
   """Sim of 3 nodes; drops some frames; STATE carries applied_sequence."""
   def __init__(self,drop=lambda ident,seq:False,stuck=None):
    self.clock=0.0;self.rx=collections.deque();self.staged={};self.applied={u:0 for u in (1,2,3)};self.drop=drop;self.stuck=stuck;self.sent=[];self.sample=0
   def send(self,m,timeout=None):
    ident=m.arbitration_id;seq=struct.unpack_from('<I',m.data,16)[0];self.sent.append((ident,seq))
    if self.drop(ident,seq):return
    if ident==0x21:
     for u in (1,2,3):
      if u!=self.stuck and self.staged.get(u)==seq:self.applied[u]=seq
     self.sample+=1
     for u in (1,2,3):
      d=STATE.pack(10,1,100+u,self.sample,self.applied[u],0,0,0,0,0,0,1,31,0)
      self.rx.append(can.Message(arbitration_id=0x2b0+u,is_extended_id=False,is_fd=True,bitrate_switch=True,data=d))
    else:self.staged[ident-0x230]=seq
   def recv(self,timeout=0):
    return self.rx.popleft() if self.rx else None
  def link(bus):
   l=object.__new__(Link);l.bus=bus;l.units=[1,2,3];l.tag=0;l.log=io.StringIO();l.states={};l.hello={};l.ready={};l.boots={}
   l.watch=ApplyWatch();l.session=None;l.at=1e9;l.hb=1;l.hb_limit=1000
   return l
  targets=[[0,0,0,0] for _ in range(3)]
  # 10% random-ish loss of TRAJECTORY/COMMIT: never raises, still progresses.
  b=Bus(drop=lambda i,q:(q*7+i)%10==0)
  with patch('canable_rc.time.monotonic',lambda:b.clock):
   l=link(b)
   for seq in range(1,201):
    b.clock=seq*.01;l.cycle(10,1,seq,targets)
    while b.rx:l.poll(0)
   self.assertTrue(all(b.applied[u]>=195 for u in (1,2,3)))
   # Each cycle is exactly 3 TRAJECTORY + 1 COMMIT: no retries, no waiting.
   self.assertEqual(len(b.sent),800)
  # A unit that stops applying is detected within the window (all-stop).
  b=Bus(stuck=3)
  with patch('canable_rc.time.monotonic',lambda:b.clock):
   l=link(b)
   with self.assertRaises(RuntimeError):
    for seq in range(1,40):
     b.clock=seq*.01;l.cycle(10,1,seq,targets)
     while b.rx:l.poll(0)
   self.assertLess(seq,20)
 def test_front_posture_id3_forward_parallel_headings(self):
  cfg=json.loads((Path(__file__).parent/'canable_rc_geometry.example.json').read_text())
  front,sign=front_posture(cfg);self.assertEqual(front,[-60,60,0]);self.assertEqual(sign,[-1,-1,1])
  jig_zero_plus_rpm_heading=[240,120,0]   # radial 120deg, ID3 forward (user statement)
  for theta in (-90,-30,0,45,90):
   local=[front[i]+theta for i in range(3)]
   motion=[(jig_zero_plus_rpm_heading[i]+local[i]+(180 if sign[i]<0 else 0))%360 for i in range(3)]
   for m in motion:self.assertAlmostEqual(m,theta%360)
   self.assertTrue(all(abs(v)<=150 for v in local))
  with self.assertRaises(RuntimeError):front_posture(dict(schema_version=2,model='three_module_mounting_yaw',reference_unit=2,jig_zero_body_yaw_deg={'1':-120,'2':0,'3':120}))
  bad=json.loads(json.dumps(cfg));bad['front_wheel_sign']['1']=1
  with self.assertRaises(RuntimeError):front_posture(bad)
  bad=json.loads(json.dumps(cfg));bad['front_local_deg']['2']=-60
  with self.assertRaises(RuntimeError):front_posture(bad)
  # Measured drive polarity flips only that unit's wire/feedback sign.
  pol=json.loads(json.dumps(cfg));pol['drive_polarity']={'1':1,'2':1,'3':-1}
  self.assertEqual(front_posture(pol),([-60,60,0],[-1,-1,-1]))
  for v in (0,2,True,'-1'):
   bad=json.loads(json.dumps(pol));bad['drive_polarity']['3']=v
   with self.assertRaises(RuntimeError):front_posture(bad)
 def test_central_v2_spin_reference_uses_measured_model_direction(self):
    self.assertEqual(spin_reference_rpm(1,15,central_v2=True),15)
    self.assertEqual(spin_reference_rpm(-1,15,central_v2=True),-15)
    self.assertEqual(spin_reference_rpm(1,15),-15)

 def test_spin_headings_are_tangent_to_radial_positions(self):
  cfg=json.loads((Path(__file__).parent/'canable_rc_geometry.example.json').read_text())
  self.assertEqual(spin_headings(cfg),[330.0,210.0,90.0])   # positions ID1 240, ID2 120, ID3 0 (+90 CCW)
  pol=json.loads(json.dumps(cfg));pol['drive_polarity']={'1':1,'2':-1,'3':1}
  self.assertEqual(spin_headings(pol),[330.0,210.0,90.0])   # measured polarity does not move modules
 def test_drive_mode_switches_only_when_wheels_slow(self):
  m=DriveMode();t=0.0
  self.assertEqual(m.update(0,.5,0,[0,0,0],t),'parallel')        # dwell not yet elapsed
  self.assertEqual(m.update(0,.5,0,[0,0,0],t+.16),'spin')
  self.assertEqual(m.update(0,0,.5,[40,0,0],t+.2),'spin')        # travel asked while a wheel still turns
  self.assertEqual(m.update(0,0,.5,[40,0,0],t+.5),'spin')
  self.assertEqual(m.update(0,0,.5,[10,-5,0],t+.51),'parallel')  # dwell already satisfied, wheels slow
  self.assertEqual(m.update(0,0,0,[0,0,0],t+1),'parallel')       # neutral keeps the mode
  self.assertEqual(m.update(.4,0,0,[0,0,0],t+1.1),'parallel')    # steer stick asks parallel
 def test_drive_mode_ignores_diagonal_and_brief_stick_crossings(self):
  m=DriveMode();t=0.0
  # Forward push with a small sideways component never asks for spin.
  for k in range(50):self.assertEqual(m.update(0,.25,.8,[0,0,0],t+k*.01),'parallel')
  # Y-dominant diagonal stays parallel.
  for k in range(50):self.assertEqual(m.update(0,.5,.6,[0,0,0],t+1+k*.01),'parallel')
  # Sideways pulse shorter than the dwell does not swing the modules.
  for k in range(10):self.assertEqual(m.update(0,.9,0,[0,0,0],t+2+k*.01),'parallel')
  self.assertEqual(m.update(0,0,.6,[0,0,0],t+2.2),'parallel')
  # Once spinning, a Y component below 2x X does not leave spin.
  for k in range(20):m.update(0,.9,0,[0,0,0],t+3+k*.01)
  self.assertEqual(m.mode,'spin')
  for k in range(50):self.assertEqual(m.update(0,.6,.9,[0,0,0],t+3.3+k*.01),'spin')
 def test_drive_mode_left_push_arcing_up_still_spins(self):
  # Right thumb pushing left arcs up-left (~40deg above horizontal): X>=Y engages spin.
  m=DriveMode()
  for k in range(20):m.update(0,-.75,-.6,[0,0,0],k*.01)
  self.assertEqual(m.mode,'spin');self.assertEqual(m.request(0,-.75,-.6),'spin')
  m=DriveMode();m.update(0,.75,-.6,[0,0,0],0)
  self.assertEqual(m.pending,'spin')   # runner holds travel at 0 while pending
 def test_bridge_spin_holds_wheels_until_posture(self):
  b=Bridge(7);b.seed([0,0,0]);fb=[0,0,0,0,0,0];first=None
  for i in range(150):
   rows=b.spin(100,[330,210,90],True,[1,2,3],fb,.01)
   fb=[r[0] for r in rows]+[r[3] for r in rows]
   if first is None and abs(rows[0][3])>0:first=i
  self.assertGreater(first,15);self.assertAlmostEqual(rows[2][3],100,places=3)
  b.close()
 def test_bridge_parallel_yaw_zero_matches_parallel_and_turns_front_left(self):
  a=Bridge(7);b=Bridge(7);a.seed([0,0,0]);b.seed([0,0,0]);fa=[0]*6;fb=[0]*6;tang=[330,210,90]
  for _ in range(100):
   ra=a.parallel(300,20,True,[1,2,3],fa,.01);rb=b.parallel_yaw(300,20,0.0,tang,True,[1,2,3],fb,.01)
   self.assertEqual(ra,rb);fa=[r[0] for r in ra]+[r[3] for r in ra];fb=list(fa)
  for _ in range(200):
   rb=b.parallel_yaw(300,0,40.0,tang,True,[1,2,3],fb,.01);fb=[r[0] for r in rb]+[r[3] for r in rb]
  self.assertGreater(rb[2][0],5);self.assertLess(rb[0][0],0);self.assertLess(rb[1][0],0)
  a.close();b.close()
 def test_decode_can_health_matches_firmware_layout(self):
  h=decode_can_health(bytes([0xf8,0x2a,5,3,2,0,255,1|2|4|16|64]))
  self.assertEqual((h['central_tec'],h['central_rec'],h['c620_tec'],h['c620_rec']),(248,42,5,3))
  self.assertEqual((h['central_busoff'],h['c620_busoff'],h['central_tec_max']),(2,0,255))
  self.assertTrue(h['central_bo'] and h['central_ep'] and h['central_ew'] and h['c620_ep'] and h['c620_tec_max_ge128'])
  self.assertFalse(h['c620_bo'] or h['c620_ew'])
 def test_wire_and_status_fields(self):
  self.assertEqual(len(frame(0x021,b'\0'*24).data),24)
  d=STATE.pack(1,2,3,4,5,6,7000,8000,9000,10000,11000,60,31,0)
  self.assertEqual(STATE.unpack(d)[6],7000);self.assertEqual(STATE.unpack(d)[8],9000)
 def test_diag_is_logged_without_establishing_health_or_progress(self):
  payload=bytearray(64)
  struct.pack_into('<hhhh',payload,32,100,-200,300,-400)
  messages=collections.deque([
   frame(0x2d3,payload),frame(0x2d2,payload),frame(0x2d3,payload[:48])])
  class Bus:
   def recv(self,timeout=0):return messages.popleft() if messages else None
  l=object.__new__(Link);l.bus=Bus();l.units=[3];l.log=io.StringIO()
  l.at=1e20;l.states={};l.hello={};l.ready={};l.boots={};l.motor_currents={}
  l.watch=ApplyWatch();l.session=None
  while messages:l.poll(0)
  records=[json.loads(line) for line in l.log.getvalue().splitlines()]
  self.assertEqual(len(records),1)
  self.assertEqual(records[0]['id'],'0x2d3')
  self.assertEqual(bytes.fromhex(records[0]['data']),payload)
  self.assertFalse(l.healthy());self.assertEqual(l.watch.applied,{})
  self.assertEqual(l.ready,{})

if __name__=='__main__':unittest.main()
