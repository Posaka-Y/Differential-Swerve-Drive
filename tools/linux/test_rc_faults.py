import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import runpy
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from evdev import ecodes
from serial import SerialException

from canable_rc import (ApplyWatch, DriveFault, Link, LogStorageError, OptionsStart, ParallelMapper,
                        PolledReader, SessionWriter, STATE, fault_fields, finish_resources)
from central_v2_rc import CentralV2Bus, CentralV2Error, DRIVE_HEADER
from odom_feedback import CENTRAL_RECORD, POSE_ID, GYRO_USED, YAW_VALID, YAW_RATE_VALID
from rc_timing import TimingTrace


def monitor(port, power):
    return dict(monitor=2, port=port, motor_en=power, can_ready=int(port == 'both'),
                estop_n=0, usb_fault_n=1, overrun_events=3, dropped=0)


class FakeSerial:
    def __init__(self):
        self.on_stop = [monitor('idle', 0)]
        self.rx = bytearray()
        self.delayed = bytearray()
        self.writes = []
        self.closed = False

    @property
    def in_waiting(self):
        pending = len(self.rx)
        self.rx.extend(self.delayed)
        self.delayed.clear()
        return pending

    def write(self, data):
        self.writes.append(data)
        if data == b'stop\n':
            for row in self.on_stop:
                self.delayed.extend(json.dumps(row).encode() + b'\n')
        return len(data)

    def read(self, size):
        data = bytes(self.rx[:size])
        del self.rx[:size]
        return data

    def reset_input_buffer(self):
        self.rx.clear()

    def flush(self):
        raise AssertionError('A bounded confirmation should avoid an unbounded flush')

    def close(self):
        self.closed = True


class CentralStopTest(unittest.TestCase):
    def setUp(self):
        self.serial = FakeSerial()
        with patch('central_v2_rc.serial.Serial', return_value=self.serial):
            self.bus = CentralV2Bus('fake', 17, odom_counts=True)

    def test_start_and_stop_keep_command_order_and_require_off_readback(self):
        self.assertEqual(self.serial.writes, [b'stop\n', b'both-raw 17\n'])
        self.serial.on_stop = [monitor('both', 1), monitor('idle', 0)]
        self.assertEqual(self.bus.shutdown(confirm=True), monitor('idle', 0))
        self.assertEqual(self.serial.writes[-1], b'stop\n')
        self.assertTrue(self.serial.closed)

    def test_power_on_readback_fails_and_closes(self):
        self.serial.on_stop = [monitor('idle', 1)]
        clock = iter(n / 100 for n in range(1000))
        with patch('central_v2_rc.time.monotonic', side_effect=lambda: next(clock)):
            with self.assertRaisesRegex(CentralV2Error, 'motor_en=0 not confirmed'):
                self.bus.shutdown(confirm=True)
        self.assertTrue(self.serial.closed)

    def test_queued_idle_and_split_binary_cannot_confirm_stop(self):
        old_idle = json.dumps(monitor('idle', 0)).encode() + b'\n'
        split = DRIVE_HEADER.pack(1, 100, 0x8000 | 0x2b3, 8) + b'\n4567890'
        self.bus.rx.extend(old_idle + split[:5])
        self.serial.rx.extend(split[5:])
        self.serial.on_stop = [monitor('both', 1)]
        clock = iter(n / 100 for n in range(1000))
        with patch('central_v2_rc.time.monotonic', side_effect=lambda: next(clock)):
            with self.assertRaisesRegex(CentralV2Error, 'motor_en=0 not confirmed'):
                self.bus.shutdown(confirm=True)
        self.assertTrue(self.serial.closed)

    def test_boolean_power_is_not_numeric_off_readback(self):
        self.serial.on_stop = [monitor('idle', False)]
        with self.assertRaisesRegex(CentralV2Error, 'Invalid Central V2 monitor status'):
            self.bus.shutdown(confirm=True)
        self.assertTrue(self.serial.closed)

    def test_cached_idle_rows_cannot_confirm_after_failed_callback(self):
        old_idle = json.dumps(monitor('idle', 0)).encode() + b'\n'
        self.bus.rx.extend(old_idle * 2)
        self.serial.on_stop = []
        clock = iter(n / 100 for n in range(1000))
        with patch('central_v2_rc.time.monotonic', side_effect=lambda: next(clock)):
            with self.assertRaisesRegex(CentralV2Error, 'motor_en=0 not confirmed'):
                self.bus.shutdown(confirm=True)

    def test_exposes_all_statuses_in_one_chunk_and_detects_stale_status(self):
        seen = []
        self.bus.on_status = lambda row, at: seen.append(row['motor_en'])
        for power in (1, 0):
            self.serial.rx.extend(json.dumps(monitor('both', power)).encode() + b'\n')
        self.assertIsNone(self.bus.recv(0))
        self.assertEqual(seen, [1, 0])
        self.assertTrue(self.bus.safe(self.bus.status_at + .79))
        self.assertEqual(self.bus.safety_issue(self.bus.status_at + .81), 'central_status_stale')

    def test_timing_instruments_central_serial(self):
        trace = TimingTrace()
        link = SimpleNamespace(central_v2=True, bus=self.bus,
                               send=lambda: None, poll=lambda: None, cycle=lambda: None, prepare=lambda: None)
        trace.instrument_link(link)
        self.bus.shutdown(confirm=True)
        self.assertGreater(trace.stats['serial_read']['count'], 0)
        self.assertEqual(trace.stats['serial_write']['count'], 1)

    def test_receive_ioctl_failure_identifies_central_transport(self):
        class UnpluggedSerial:
            @property
            def in_waiting(self):
                raise OSError('serial device removed')

        self.bus.link = UnpluggedSerial()
        with self.assertRaisesRegex(CentralV2Error, 'USB receive unavailable'):
            self.bus.recv(0)

    def test_queued_state_and_ready_keep_usb_read_time(self):
        state = STATE.pack(10, 1, 103, 4, 3, 0, 0, 0, 0, 0, 0, 32, 31, 0)
        ready = struct.pack('<QQQIIII8x', 10, 1, 103, 1, 3, 0, 3)
        for ident, payload in [(0x123, b''), (0x2b3, state), (0x423, ready)]:
            self.serial.rx.extend(DRIVE_HEADER.pack(1, 100, 0x8000 | ident, len(payload)) + payload)
        self.bus.keep_at = 100
        with patch('central_v2_rc.time.monotonic', return_value=5):
            self.assertEqual(self.bus.recv(0).arbitration_id, 0x123)
        link = Link.__new__(Link)
        link.bus, link.central_v2 = self.bus, True
        link.units, link.tag, link.log = [3], 123, io.StringIO()
        link.states, link.ready, link.boots = {}, {}, {}
        link.hello = {3: (103, 123, 2, 1)}
        link.session, link.watch = (10, 1), ApplyWatch()
        with patch('canable_rc.time.monotonic', return_value=5.4):
            link.poll()
            link.poll()
            self.assertFalse(link.healthy())
            self.assertIsNone(link.ack(3, 10, 1))
            self.assertEqual(link.states[3][0], 5)
            self.assertEqual(link.ready[3][0], 5)
            self.assertEqual(link.watch.applied, {})

    def test_invalid_new_odom_pose_invalidates_cached_pose_immediately(self):
        valid = dict(id=hex(POSE_ID), boot=7, frame_epoch=1, config_revision=3,
                     value=dict(validity=YAW_VALID | YAW_RATE_VALID, flags=GYRO_USED,
                                yaw_deg=10, yaw_degps=0, vx_mps=0, vy_mps=0, x_mm=0, y_mm=0))
        invalid = dict(valid, value=dict(valid['value'], validity=0))
        self.bus.decoder.feed = self._pose_feeder(valid, invalid)
        for timestamp in (1, 1.01):
            self.serial.rx.extend(CENTRAL_RECORD.pack(0, 100, POSE_ID, 8, b'12345678'))
            with patch('central_v2_rc.time.monotonic', return_value=timestamp):
                self.bus.recv(0)
            if timestamp == 1:
                self.assertIsNotNone(self.bus.latest(timestamp))
        self.assertIsNone(self.bus.latest(1.01))

    @staticmethod
    def _pose_feeder(*samples):
        pending = iter(samples)
        return lambda *_: next(pending)


class ControllerStartTest(unittest.TestCase):
    def test_release_and_press_must_be_fresh_in_same_generation(self):
        mapper = ParallelMapper()
        mapper.set_connected(True)
        gate = OptionsStart()

        def sample(generation, pressed, *, age=0):
            mapper.update_button(ecodes.BTN_START, pressed, now=1)
            return gate.update(mapper.snapshot(now=1 + age), generation)

        self.assertFalse(sample(1, False))
        self.assertFalse(sample(1, True, age=.101))
        self.assertFalse(sample(1, True))
        self.assertFalse(sample(1, False))
        self.assertFalse(sample(2, True))
        self.assertFalse(sample(2, False))
        self.assertTrue(sample(2, True))
        self.assertFalse(sample(2, True))

    def test_failed_axis_does_not_publish_buttons_or_refresh_past_axes(self):
        reader = PolledReader()

        def absinfo(code):
            return SimpleNamespace(value=128, min=0, max=255)

        device = SimpleNamespace(active_keys=lambda: [], absinfo=absinfo,
                                 path='/dev/fake', name='test', uniq='', info=SimpleNamespace(bustype=3))
        reader._initialize_from_device(device)
        previous, generation = reader.sample()
        self.assertEqual(generation, 1)
        self.assertTrue(previous.neutral)
        device.active_keys = lambda: [ecodes.BTN_START, ecodes.BTN_TR]
        device.absinfo = lambda code: None if code == ecodes.ABS_RY else absinfo(code)
        with self.assertRaises(OSError):
            reader._sample_device(device)
        current, generation = reader.sample()
        self.assertEqual(generation, 1)
        self.assertEqual(current.sample_sequence, previous.sample_sequence)
        self.assertFalse(current.options or current.deadman)

    def test_slow_ioctl_retains_start_of_acquisition_timestamp(self):
        reader = PolledReader()
        class SlowDevice:
            path, name, uniq = '/dev/fake', 'test', ''
            info = SimpleNamespace(bustype=3)

            def active_keys(self):
                return [ecodes.BTN_START]

            def absinfo(self, code):
                return SimpleNamespace(value=128, min=0, max=255)

        with patch('canable_rc.time.monotonic', side_effect=[1, 1.11]):
            reader._initialize_from_device(SlowDevice())
            sample, generation = reader.sample()
        self.assertGreaterEqual(sample.sample_age_ms, 100)
        self.assertFalse(OptionsStart().update(sample, generation))


class RunnerFailureTest(unittest.TestCase):
    def test_entry_point_logs_monitor_only_shutdown_and_primary_usb_loss(self):
        script = Path(__file__).with_name('drive_rc.py')

        class MonitorSerial(FakeSerial):
            def __init__(self, unplug):
                super().__init__()
                self.unplug = unplug
                self.active = False

            @property
            def in_waiting(self):
                if self.active and self.unplug:
                    raise OSError('original USB read failure')
                return super().in_waiting

            def write(self, data):
                if self.active and self.unplug:
                    raise SerialException('secondary USB stop failure')
                written = super().write(data)
                if data.startswith(b'both '):
                    self.active = True
                    self.rx.extend(json.dumps(monitor('both', 0)).encode() + b'\n')
                return written

        for unplug in (False, True):
            with self.subTest(unplug=unplug), tempfile.TemporaryDirectory() as directory:
                log = Path(directory) / 'manual.jsonl'
                port = MonitorSerial(unplug)
                args = [str(script), '--port', 'fake', '--seconds', '.02', '--tag', '00000001', '--output', str(log)]
                with (patch.object(sys, 'argv', args), patch('signal.signal'),
                      patch('central_v2_rc.serial.Serial', return_value=port),
                      patch('canable_rc.next_boot', return_value=17),
                      patch('canable_rc.reserve_subscription_counter', return_value=(17, 200)),
                      patch('canable_rc.PolledReader.start'), redirect_stdout(io.StringIO())):
                    if unplug:
                        with self.assertRaisesRegex(CentralV2Error, 'original USB read failure'):
                            runpy.run_path(str(script), run_name='__main__')
                    else:
                        runpy.run_path(str(script), run_name='__main__')
                events = {row['event']: row for row in map(json.loads, log.read_text().splitlines()) if 'event' in row}
                self.assertTrue(port.closed)
                self.assertFalse(any(command.startswith(b'power') for command in port.writes))
                if unplug:
                    self.assertEqual(events['rc_fault']['code'], 'central_usb_session')
                    self.assertIn('secondary USB stop failure', events['rc_stop_unconfirmed']['reason'])
                else:
                    self.assertEqual(events['rc_stop_confirmed']['motor_en'], 0)


class FaultEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.link = Link.__new__(Link)
        self.link.central_v2 = True
        self.link.units = [1, 2, 3]
        self.link.tag = 0x73b11c18
        self.link.watch = ApplyWatch()
        self.link.ready = {}
        self.link.can_health = {3: (9.9, dict(central_tec=0, c620_tec=128))}
        self.link.hello = {u: (100 + u, self.link.tag, 2, 1) for u in self.link.units}
        self.link.states = {u: (9.98, (0, 0, 100 + u, 90, 3, 0, 0, 0, 0, 0, 0, 32, 31, 0))
                            for u in self.link.units}
        self.link.bus = SimpleNamespace(status=monitor('both', 1), status_at=9.55, last_rx_at=9.98,
                                        latest=lambda now: True)

    def test_unit_state_gap_and_shared_failure_have_different_scopes(self):
        error = DriveFault('drive_feedback_lost', 'Drive feedback lost')
        at, state = self.link.states[3]
        self.link.states[3] = (9.87, state)
        with patch('canable_rc.time.monotonic', return_value=10):
            fields = fault_fields(error, self.link, phase='armed')
            self.assertEqual(fields['scope'], 'unit_feedback_path')
            self.assertEqual(fields['suspect_units'], [3])
            self.assertEqual(fields['units'][3]['issues'], ['state_stale'])
            self.assertEqual(fields['units'][3]['can_health']['c620_tec'], 128)
            self.assertTrue(fields['odom_fresh'])
            self.assertEqual(fields['central_status']['overrun_events'], 3)
            self.link.states[1] = (9.88, self.link.states[1][1])
            fields = fault_fields(error, self.link, phase='armed')
            self.assertEqual(fields['scope'], 'shared_drive_path')
            self.assertNotIn('suspect_units', fields)
            fields = fault_fields(SerialException('unplugged'), self.link, phase='armed')
            self.assertEqual(fields['code'], 'central_usb_session')
            self.assertEqual(fields['scope'], 'central_usb_or_relay')

    def test_stale_odom_with_and_without_recent_usb_bytes(self):
        error = DriveFault('odom_feedback_lost', 'ODOM disappeared')
        with patch('canable_rc.time.monotonic', return_value=10):
            self.assertEqual(fault_fields(error, self.link, phase='armed')['scope'], 'odom_path')
            self.link.bus.last_rx_at = 9.91
            fields = fault_fields(error, self.link, phase='armed')
            self.assertEqual(fields['central_rx_age_ms'], 90)
            self.assertEqual(fields['scope'], 'central_usb_or_relay')

    def test_apply_stall_is_known_before_printing_or_sending_another_cycle(self):
        self.link.session = (10, 1)
        self.link.bus.cycle = lambda _: self.fail('Cycle sent after confirmed apply stall')
        self.link.log = io.StringIO()
        self.link.watch.record_sent(1, 9.7)
        self.link.watch.confirm(1, 1)
        self.link.watch.confirm(2, 1)
        with patch('canable_rc.time.monotonic', return_value=10):
            with self.assertRaisesRegex(DriveFault, r'units \[3\]'):
                self.link.cycle(10, 1, 5, [[0] * 4] * 3)

    def test_cleanup_error_does_not_mask_transport_loss_or_skip_other_closers(self):
        closed = []

        def bad_log():
            raise OSError('disk full')

        with self.assertRaisesRegex(SerialException, 'USB unplugged'):
            try:
                raise SerialException('USB unplugged')
            finally:
                finish_resources(bad_log, lambda: closed.append('bridge'))
        self.assertEqual(closed, ['bridge'])
        with self.assertRaisesRegex(OSError, 'disk full'):
            finish_resources(bad_log, lambda: closed.append('console'))
        self.assertEqual(closed, ['bridge', 'console'])

    def test_storage_fault_has_an_independent_code(self):
        output = io.StringIO()
        with patch.object(output, 'flush', side_effect=OSError('disk full')):
            writer = SessionWriter(output)
            writer.write('test\n')
            with self.assertRaisesRegex(LogStorageError, 'disk full') as error:
                writer.close()
        self.assertEqual(fault_fields(error.exception, phase='close_log')['code'], 'log_storage_failed')


if __name__ == '__main__':
    unittest.main()
