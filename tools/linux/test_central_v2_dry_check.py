"""Exercise the excitation-off checks with an offline feed and a fake clock."""
from collections import Counter
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from central_v2_dry_check import DryCheckError, central_port, guarded_check, main


class FakeLink:
    def __init__(self, scenario):
        self.scenario = scenario
        self.now = 50.
        self.hello = {}
        self.states = {}
        self.ready = {}
        self.can_health = {}
        self.cycle_count = 0
        self.prepared = False
        self.stopped = False
        self.closed = False
        self.host = 99
        self.epoch = 1
        self.samples = Counter()
        self.bus = SimpleNamespace(
            status=None, status_at=0., shutdown=self.shutdown,
            decoder=SimpleNamespace(samples=self.samples, summary=self.summary),
        )

    def summary(self):
        return {'samples': dict(self.samples), 'sequence_gaps': {}, 'errors': {}}

    def poll(self, wait):
        self.now += max(wait, .001)
        if self.scenario != 'status_stale' or not self.prepared:
            self.bus.status = dict(monitor=2, port='both', can_ready=1, motor_en=0,
                                   estop_n=int(self.scenario == 'estop'), usb_fault_n=1)
            self.bus.status_at = self.now
            if self.scenario == 'power_on' and self.cycle_count == 1:
                self.bus.on_status(dict(self.bus.status, motor_en=1), self.now)
            if self.bus.on_status is not None:
                self.bus.on_status(self.bus.status, self.now)

        for unit in (1, 2, 3):
            boot = 8 + unit
            if self.scenario != 'missing_hello' or unit != 2:
                self.hello[unit] = (boot, int('dffe3202', 16), 2, 1)
            if self.scenario == 'missing_state' and unit == 3:
                continue
            if self.scenario == 'stale_state' and unit == 2 and self.prepared:
                continue
            host = 0 if not self.prepared else self.host
            if self.scenario == 'wrong_epoch' and self.cycle_count == 100 and unit == 3:
                host = 1
            applied = 99 if self.scenario == 'not_applied' and self.cycle_count == 100 and unit == 2 else self.cycle_count
            flags = 0x24
            if unit == 1 and (self.scenario == 'unit_permitted'
                              or self.scenario == 'prepare_permitted' and self.prepared):
                flags |= 1
            if self.scenario == 'uncalibrated' and unit == 3:
                flags &= ~32
            validity = 0 if self.scenario == 'invalid_steer' and unit == 2 else 1
            self.states[unit] = (
                self.now, (host, 1, boot, 1, applied, 0, 5000, 0, 0, 0, 0, flags, validity, 0)
            )
            self.on_state(unit, *self.states[unit])

        if self.scenario == 'missing_pose' or self.scenario == 'stale_pose' and self.prepared:
            return
        for ident in (0x304, 0x344):
            if self.scenario == 'missing_counts' and ident == 0x344:
                continue
            self.samples[ident] += 1
            boot = 22 if self.scenario == 'odom_reboot' and self.cycle_count >= 1 else 21
            if self.scenario == 'counts_generation' and ident == 0x344:
                boot = 20
            value = dict(yaw_deg=0, yaw_degps=0, vx_mps=0, vy_mps=0, flags=2,
                         validity=0 if self.scenario == 'invalid_pose' else 0x24, x_mm=0, y_mm=0)
            self.bus.on_record(dict(id=hex(ident), boot=boot, frame_epoch=1, config_revision=5,
                                    received_monotonic_s=self.now, value=value))

    def prepare(self, host, epoch):
        self.prepared = True
        if self.scenario == 'prepare_permitted':
            self.poll(.001)
        if self.scenario == 'no_ready':
            fault = RuntimeError('PREPARE not acknowledged by drive units [2]')
            fault.code = 'drive_prepare_timeout'
            raise fault

    def ack(self, unit, host, epoch):
        if unit != 2:
            return (host, epoch, self.hello[unit][0], epoch, 1)

    def cycle(self, host, epoch, seq, goals):
        if (host, epoch) != (self.host, self.epoch) or goals != [[5., 0, 0, 0]] * 3:
            raise ValueError('Wrong session or goals')
        self.cycle_count = seq

    def stop(self):
        self.stopped = True

    def shutdown(self, *, confirm):
        self.closed = confirm
        if self.scenario in {'stop_failed', 'missing_state'}:
            raise RuntimeError('idle readback timeout')
        return {'port': 'idle', 'motor_en': 0}


class DryCheckTests(unittest.TestCase):
    def check(self, scenario, expected=None, *, counts=False, tag=None):
        link = FakeLink(scenario)
        log = StringIO()
        with patch('central_v2_dry_check.time.monotonic', side_effect=lambda: link.now), \
                patch('sys.stdout', StringIO()) as stdout, patch('sys.stderr', StringIO()) as stderr:
            if expected:
                with self.assertRaisesRegex(DryCheckError, expected):
                    guarded_check(link, log, tag, counts, lambda: link.host)
                self.assertNotIn('Applied', stdout.getvalue())
            else:
                guarded_check(link, log, tag, counts, lambda: link.host)
                self.assertEqual(link.cycle_count, 100)
                self.assertIn('Applied', stdout.getvalue())
                self.assertIn('dry_stop_status', log.getvalue())
        self.assertTrue(link.stopped)
        self.assertTrue(link.closed)
        return link, log.getvalue(), stderr.getvalue()

    def test_success(self):
        self.check('ok', counts=True, tag=int('dffe3202', 16))

    def test_preflight_reports_units_and_odom(self):
        for case, message in (
            ('missing_hello', 'ID2 HELLOなし'), ('missing_state', 'ID3 STATEなし'),
            ('unit_permitted', 'ID1 OUTPUT_PERMITTED=1'), ('estop', 'estop_n=1'),
            ('uncalibrated', 'ID3 CALIBRATED=0'), ('invalid_steer', 'ID2 AMT22の舵角無効'),
            ('missing_pose', 'F405 0x304 有効受信なし'), ('invalid_pose', 'F405 0x304 姿勢無効'),
            ('missing_counts', 'F405 0x344 有効受信なし'), ('counts_generation', '世代が不一致'),
        ):
            with self.subTest(case=case):
                link, log, _ = self.check(case, message, counts=True)
                self.assertFalse(link.prepared)
                self.assertIn('dry_failure', log)
        self.check('ok', r'ID1 HELLO build=dffe3202.*要求 01020304', tag=int('01020304', 16))

    def test_freshness_power_and_epoch_are_enforced(self):
        for case, message in (
            ('power_on', 'motor_en=1'), ('stale_state', 'ID2 STATEが古い'),
            ('stale_pose', 'F405 0x304 有効受信なし'), ('status_stale', '中央USBの状態応答が古い'),
            ('odom_reboot', '世代が変化'), ('wrong_epoch', r'ID3 applied=100/100'),
            ('not_applied', 'ID2 applied=99/100'), ('no_ready', 'ID2 READYなし'),
            ('prepare_permitted', r'PREPARE.*ID1 OUTPUT_PERMITTED=1'),
        ):
            with self.subTest(case=case):
                self.check(case, message)

    def test_stop_confirmation_preserves_original_error(self):
        _, log, stderr = self.check('missing_state', 'ID3 STATEなし')
        self.assertIn('idle readback timeout', stderr)
        self.assertIn('"dry_stop_error": {"reason": "idle readback timeout"}', log)
        self.check('stop_failed', '停止後の中央idle・励磁OFFを確認できません')

    def test_usb_failure_reports_inventory_and_returns_nonzero(self):
        with patch('central_v2_dry_check.central_port', side_effect=DryCheckError('USB CDC一覧 なし')), \
                patch('sys.stderr', StringIO()) as stderr:
            self.assertEqual(main(['/nonexistent']), 1)
            self.assertIn('USB CDC一覧', stderr.getvalue())

    def test_usb_selection_requires_one_live_candidate(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'other').touch()
            with self.assertRaisesRegex(DryCheckError, '候補 0 件.*other'):
                central_port(directory)
            candidate = directory / 'usb-Central_V2'
            candidate.symlink_to(directory / 'other')
            self.assertEqual(central_port(directory), candidate)
            second = directory / 'usb-Central_V2_second'
            second.symlink_to(directory / 'missing')
            with self.assertRaisesRegex(DryCheckError, '候補 2 件'):
                central_port(directory)


if __name__ == '__main__':
    unittest.main()
