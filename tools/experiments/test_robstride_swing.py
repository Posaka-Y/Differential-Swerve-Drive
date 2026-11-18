"""Transport fragmentation/noise and trajectory physical-bound regression checks."""
import io
import json
import math
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import robstride_swing
from robstride_swing import extract, frame, trajectory


class SwingTests(unittest.TestCase):
    def test_blocked_fixture_aborts_and_disables(self):
        clock = [0.]

        class FakeMotor:
            last = None

            def __init__(self, args, log):
                FakeMotor.last = self
                self.parameters = {0x7005: 5, 0x7018: 1., 0x7017: .1, 0x701A: 1.}
                self.disabled = 0
                self.closed = False
                self.port = SimpleNamespace(close=lambda: setattr(self, 'closed', True))
                self.events = []

            def read(self, parameter, integer=False):
                return self.parameters.get(parameter, 0.)  # shaft blocked at zero

            def write(self, parameter, value, integer=False):
                self.parameters[parameter] = value
                return bytes(8)

            def exchange(self, kind):
                return bytes(8)

            def send(self, kind):
                self.disabled += kind == 4

            def event(self, **values):
                self.events.append(values)

        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(ratio=1, current_limit=1, travel_deg=7,
                                   amplitude_deg=5, vmax=.1, amax=.1,
                                   motor_id=1, execute=True, capture_hz=50,
                                   output=Path(tmp)/'run', origin_json=None, model='rs-02', direction=1,
                                   return_only=False, motor_speed_limit=None)
            with patch.object(robstride_swing, 'MotorLink', FakeMotor), \
                 patch.object(robstride_swing.time, 'perf_counter', lambda: clock[0]), \
                 patch.object(robstride_swing.time, 'sleep', lambda t: clock.__setitem__(0, clock[0]+t)):
                with self.assertRaisesRegex(RuntimeError, 'Current limit with stalled motion'):
                    robstride_swing.run(args)
            self.assertTrue(FakeMotor.last.closed)
            self.assertEqual(FakeMotor.last.disabled, 3)
            self.assertLess(clock[0], 8)
            self.assertTrue(any(x.get('result') == 'aborted' for x in FakeMotor.last.events))

    def test_serial_fragmentation_and_resynchronization(self):
        packet = frame(0x1100FF01, bytes(range(8)))
        for split in range(len(packet)+1):
            buffer = bytearray(b'noise\r\n'+packet[:split])
            result = extract(buffer)
            buffer.extend(packet[split:]+packet)
            result += extract(buffer)
            self.assertEqual(result, [(0x1100FF01, bytes(range(8)))]*2)

    def test_bounded_trajectory_and_closed_return(self):
        for degrees, vmax, amax in [(5, .1, .1), (30, .2, .2), (1, .2, .2)]:
            amplitude = math.radians(degrees)
            rows = trajectory(amplitude, vmax, amax, 50)
            self.assertLessEqual(max(abs(r[2]) for r in rows), amplitude+1e-12)
            self.assertLessEqual(max(abs(r[3]) for r in rows), vmax+1e-12)
            self.assertLessEqual(max(abs(r[4]) for r in rows), amax+1e-12)
            self.assertAlmostEqual(rows[-1][2], 0)
            self.assertEqual(rows[-1][3:5], (0., 0.))
            # Check emitted position samples also respect the speed bound.
            for a, b in zip(rows, rows[1:]):
                self.assertLessEqual(abs(b[2]-a[2])*50, vmax+1e-10)

    def test_return_to_saved_zero_is_monotone_and_bounded(self):
        for start in [-.05, .05]:
            rows = robstride_swing.return_trajectory(start, .05, .1)
            self.assertEqual(rows[-1][2], 0.)
            self.assertLessEqual(max(abs(x[3]) for x in rows), .05+1e-12)
            self.assertLessEqual(max(abs(x[4]) for x in rows), .1+1e-12)
            for a, b in zip(rows, rows[1:]):
                self.assertLessEqual(abs(b[2]), abs(a[2])+1e-12)

    def test_pp_reference_limits(self):
        for amplitude in [math.radians(5),math.radians(25)]:
            rows=robstride_swing.pp_trajectory(amplitude,.05,.05)
            self.assertLessEqual(max(abs(x[2]) for x in rows),amplitude+1e-12)
            self.assertLessEqual(max(abs(x[3]) for x in rows),.05+1e-12)
            self.assertLessEqual(max(abs(x[4]) for x in rows),.05+1e-12)
            self.assertEqual(rows[-1][2],0.)


BASELINE = {'position_kp': 30., 'velocity_kp': 5., 'velocity_ki': .02,
            'velocity_filter': .1, 'pp_velocity_max': 10., 'pp_acceleration': 10.}


class TrackingMotor:
    """Fake RS02: follows loc_ref exactly, replies in run mode (type 2, mode 2)."""
    last = None
    fail_restore = False

    def __init__(self, args, log):
        TrackingMotor.last = self
        self.parameters = {0x7005: 5, 0x7019: 0., 0x701A: .2, 0x701B: 0.,
                           0x701E: 30., 0x701F: 5., 0x7020: .02}
        self.reads, self.writes, self.kinds, self.events = [], [], [], []
        self.enabled = False
        self.last_can_id = 0x020001FF
        self.port = SimpleNamespace(close=lambda: None)

    def read(self, parameter, integer=False):
        self.reads.append(parameter)
        return self.parameters.get(parameter, 0.)

    def write(self, parameter, value, integer=False):
        if TrackingMotor.fail_restore and not self.enabled and parameter == 0x701F and value == 5.:
            raise TimeoutError('simulated restore loss')
        self.writes.append((parameter, value, self.enabled))
        self.parameters[parameter] = value
        if parameter == 0x7016:
            self.parameters[0x7019] = value
        self.last_can_id = (2 << 24) | ((2 if self.enabled else 0) << 22) | 0x01FF
        return bytes.fromhex('83247fed7fff00fa')

    def exchange(self, kind):
        self.kinds.append(kind)
        if kind == 4 and TrackingMotor.disable_ack_lost and self.kinds.count(4) > 1:
            raise TimeoutError('simulated USB loss after sequence')
        self.enabled = kind == 3
        self.last_can_id = (2 << 24) | ((2 if self.enabled else 0) << 22) | 0x01FF
        return bytes(8)

    def send(self, kind):
        self.kinds.append(kind)
        self.enabled = False

    disable_ack_lost = False

    def event(self, **values):
        self.events.append(values)


def run_args(tmp, **extra):
    values = dict(ratio=1, current_limit=2, travel_deg=7, amplitude_deg=5, vmax=.05,
                  amax=.1, motor_id=1, execute=True, capture_hz=50,
                  output=Path(tmp)/'run', origin_json=None, model='rs-02', direction=1,
                  return_only=False, motor_speed_limit=.1, profile='csp',
                  control_hz=50, telemetry='full', temp_gain=None, gain_baseline=None)
    values.update(extra)
    return SimpleNamespace(**values)


class ControllerCandidateTests(unittest.TestCase):
    def simulate(self, args):
        clock = [0.]
        TrackingMotor.fail_restore = False
        with patch.object(robstride_swing, 'MotorLink', TrackingMotor), \
             patch.object(robstride_swing.time, 'perf_counter', lambda: clock[0]), \
             patch.object(robstride_swing.time, 'sleep', lambda t: clock.__setitem__(0, clock[0]+t)):
            robstride_swing.run(args)
        return TrackingMotor.last

    def baseline_file(self, tmp):
        path = Path(tmp)/'gains.json'
        path.write_text(json.dumps(BASELINE))
        return path

    def test_lean_100hz_completes_without_701b_and_decodes_feedback(self):
        with tempfile.TemporaryDirectory() as tmp:
            motor = self.simulate(run_args(tmp, control_hz=100, telemetry='lean'))
            self.assertNotIn(0x701B, motor.reads)
            rows = [e for e in motor.events if 'segment' in e]
            self.assertEqual(len(rows), len(trajectory(math.radians(5), .05, .1, 100)))
            self.assertTrue(all(r['fb_fresh'] and r['fb_mode'] == 2 for r in rows))
            self.assertAlmostEqual(rows[0]['fb_temperature_c'], 25.)
            self.assertTrue(any(e.get('result') == 'sequence_complete' for e in motor.events))

    def test_temporary_gain_written_disabled_and_restored_after_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            motor = self.simulate(run_args(tmp, temp_gain=['spd_kp=7.5'],
                                           gain_baseline=self.baseline_file(tmp)))
            gain_writes = [w for w in motor.writes if w[0] == 0x701F]
            self.assertEqual([w[1] for w in gain_writes], [7.5, 5.])
            self.assertTrue(all(not w[2] for w in gain_writes), 'gains only written while disabled')
            self.assertEqual(motor.parameters[0x701F], 5.)
            restore = [e for e in motor.events if 'gain_restore' in e][0]
            self.assertTrue(restore['gains_restored'])
            # One acknowledged shutdown, without a preceding unacknowledged burst.
            self.assertEqual(motor.kinds[-1], 4)
            self.assertEqual(motor.kinds.count(4), 2)  # pre-config + shutdown

    def test_restore_failure_is_loud_and_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = run_args(tmp, temp_gain=['spd_kp=7.5'], gain_baseline=self.baseline_file(tmp))
            clock = [0.]
            with patch.object(robstride_swing, 'MotorLink', TrackingMotor), \
                 patch.object(robstride_swing.time, 'perf_counter', lambda: clock[0]), \
                 patch.object(robstride_swing.time, 'sleep', lambda t: clock.__setitem__(0, clock[0]+t)), \
                 patch('sys.stderr', io.StringIO()):
                TrackingMotor.fail_restore = True
                try:
                    with self.assertRaisesRegex(RuntimeError, 'Gain restore failed'):
                        robstride_swing.run(args)
                finally:
                    TrackingMotor.fail_restore = False
            self.assertTrue((args.output/'GAIN_RESTORE_FAILED.json').exists())

    def test_gain_experiment_refuses_unsafe_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.baseline_file(tmp)
            for extra in [dict(temp_gain=['spd_kp=20'], gain_baseline=path),
                          dict(temp_gain=['spd_filter=.2'], gain_baseline=path),
                          dict(temp_gain=['spd_kp=7.5']),
                          dict(temp_gain=['spd_kp=7.5'], gain_baseline=path, amplitude_deg=10, travel_deg=12),
                          dict(current_limit=2.5)]:
                with self.assertRaises(ValueError):
                    robstride_swing.run(run_args(tmp, **extra))
                self.assertFalse((Path(tmp)/'run').exists(), 'rejected before any output/port')

    def test_live_gain_mismatch_aborts_without_writing_gains(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = run_args(tmp, temp_gain=['spd_kp=7.5'], gain_baseline=self.baseline_file(tmp))
            original = TrackingMotor.__init__
            def drifted(self, a, log):
                original(self, a, log)
                self.parameters[0x701F] = 6.
            with patch.object(TrackingMotor, '__init__', drifted):
                with self.assertRaisesRegex(RuntimeError, 'differs from baseline'):
                    self.simulate(args)
            self.assertFalse(any(w[0] == 0x701F for w in TrackingMotor.last.writes))
            self.assertFalse(any('gain_restore' in e for e in TrackingMotor.last.events))

    def test_run_mode_loss_aborts(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = TrackingMotor.write
            def drop(self, parameter, value, integer=False):
                payload = original(self, parameter, value, integer)
                if parameter == 0x7016 and self.enabled and len(self.writes) > 30:
                    self.last_can_id = 0x020001FF  # mode 0 reset
                return payload
            with patch.object(TrackingMotor, 'write', drop):
                with self.assertRaisesRegex(RuntimeError, 'left run mode'):
                    self.simulate(run_args(tmp))

    def test_forbidden_frame_types_never_reach_port(self):
        link = robstride_swing.MotorLink.__new__(robstride_swing.MotorLink)
        written = []
        link.device, link.log = 1, io.StringIO()
        link.port = SimpleNamespace(write=written.append)
        for kind in (6, 7, 22, 23, 25):
            with self.assertRaises(ValueError):
                link.send(kind)
        link.send(4)
        self.assertEqual(len(written), 1)

    def test_feedback_decode_matches_recorded_disable_reply(self):
        fb = robstride_swing.decode_feedback(bytes.fromhex('83247fed7fff00fa'), 'rs-02', 0x020001FF)
        self.assertAlmostEqual(fb['fb_position_rad'], .3085, places=3)  # fixture zero ~0.3087
        self.assertAlmostEqual(fb['fb_temperature_c'], 25.)
        self.assertEqual((fb['fb_mode'], fb['fb_fault_bits']), (0, 0))
        self.assertIsNone(robstride_swing.decode_feedback(bytes(8), 'rs-03'))

    def test_return_only_drives_to_saved_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp)/'zero.json'
            origin.write_text(json.dumps({'motor_id': 1, 'model': 'rs-02', 'position_rad': .3087}))
            original = TrackingMotor.__init__
            def displaced(self, a, log):
                original(self, a, log)
                self.parameters[0x7019] = .3087+math.radians(2.76)  # stopped off-zero
            with patch.object(TrackingMotor, '__init__', displaced):
                motor = self.simulate(run_args(tmp, return_only=True, origin_json=origin,
                                               vmax=.05, amax=.05))
            rows = [e for e in motor.events if 'segment' in e]
            self.assertEqual(rows[-1]['segment'], 'zero_hold')
            self.assertAlmostEqual(rows[-1]['command_rad'], .3087, places=9)
            self.assertAlmostEqual(motor.parameters[0x7019], .3087, places=9)
            commands = [r['command_rad'] for r in rows]
            self.assertTrue(all(b <= a+1e-12 for a, b in zip(commands, commands[1:])), 'monotone')
            steps = [abs(b-a)*50 for a, b in zip(commands, commands[1:])]
            self.assertLessEqual(max(steps), .005+1e-9)  # slow return reference
            self.assertTrue(any(e.get('result') == 'sequence_complete' for e in motor.events))

    def test_return_only_refuses_outside_travel(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp)/'zero.json'
            origin.write_text(json.dumps({'motor_id': 1, 'model': 'rs-02', 'position_rad': 0.}))
            original = TrackingMotor.__init__
            def far(self, a, log):
                original(self, a, log)
                self.parameters[0x7019] = math.radians(9)
            with patch.object(TrackingMotor, '__init__', far):
                with self.assertRaisesRegex(RuntimeError, 'outside declared return travel'):
                    self.simulate(run_args(tmp, return_only=True, origin_json=origin))
            self.assertNotIn(3, TrackingMotor.last.kinds, 'never enabled')

    def test_unconfirmed_disable_blocks_restore_and_next_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = run_args(tmp, temp_gain=['spd_kp=7.5'], gain_baseline=self.baseline_file(tmp))
            TrackingMotor.disable_ack_lost = True
            try:
                with self.assertRaisesRegex(RuntimeError, 'Gain restore failed'), \
                     patch('sys.stderr', io.StringIO()):
                    self.simulate(args)
            finally:
                TrackingMotor.disable_ack_lost = False
            motor = TrackingMotor.last
            self.assertEqual([w[1] for w in motor.writes if w[0] == 0x701F], [7.5], 'no write without ACK')
            marker = Path(tmp)/'GAIN_RESTORE_REQUIRED.json'
            self.assertTrue(marker.exists())
            with self.assertRaisesRegex(RuntimeError, 'restore-gains first'):
                robstride_swing.run(run_args(tmp, output=Path(tmp)/'run2'))
            # restore-gains with confirmed DISABLE clears the block.
            restore = SimpleNamespace(execute=True, gain_baseline=self.baseline_file(tmp),
                                      output=Path(tmp)/'restore', motor_id=1)
            motor.parameters[0x701F] = 7.5
            with patch.object(robstride_swing, 'MotorLink', lambda a, log: motor), \
                 patch('sys.stdout', io.StringIO()):
                summary = robstride_swing.restore_gains_command(restore)
            self.assertTrue(summary['ok'] and summary['disable_confirm']['confirmed'])
            self.assertEqual(motor.parameters[0x701F], 5.)
            self.assertFalse(marker.exists())

    def test_100hz_reference_respects_bounds(self):
        rows = trajectory(math.radians(5), .05, .1, 100)
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(abs(b[2]-a[2])*100, .05+1e-10)


if __name__ == '__main__':
    unittest.main()
