"""Exercise the read-only field CLI with session logs from each phase."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from field_diagnose import main


class FieldDiagnoseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.session = self.root / '.local/manual-rc/20261203-123400-a'
        self.session.mkdir(parents=True)

    def log(self, relative, *rows, session=None):
        path = (session or self.session) / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open('wb') as stream:
            for row in rows:
                stream.write(row if isinstance(row, bytes) else (json.dumps(row) + '\n').encode())
        return path

    def report(self, args=None):
        output = StringIO()
        with redirect_stdout(output), patch('field_diagnose.ROOT', self.root):
            result = main([str(self.session)] if args is None else args)
        return result, output.getvalue()

    def test_first_drive_fault_and_phase_scoped_stop(self):
        self.log('dry/dry.jsonl', {'dry_stop_status': {'port': 'idle', 'motor_en': 0}})
        self.log('manual.jsonl', {
            'event': 'rc_fault', 'code': 'drive_feedback_lost', 'phase': 'active',
            'scope': 'unit_feedback_path', 'reason': 'first issue',
            'units': {'3': {'state_age_ms': 112.3, 'status_flags': 36, 'error_flags': 0,
                            'validity': 1, 'issues': ['state_stale']}},
        }, {'event': 'rc_fault', 'reason': 'later issue'},
            {'event': 'rc_stop_unconfirmed', 'reason': 'USB disconnected'})
        result, output = self.report()
        self.assertEqual(result, 0)
        dry, drive = output.split('手動・ベンチ運転')
        self.assertIn('停止読戻し 確認（port=idle / motor_en=0）', dry)
        self.assertIn('停止読戻し 未確認（USB disconnected）', drive)
        self.assertIn('first issue', drive)
        self.assertNotIn('later issue', drive)
        self.assertIn('ID3 STATE age=112.3 ms / flags=0x24', drive)
        self.assertIn('対象IDの給電・DIP', drive)

    def test_specific_codes_override_generic_central_scope(self):
        for code, hint in (
            ('central_estop', 'ループ戻り・ループ側給電'),
            ('central_usb_fault', 'USB系異常入力（usb_fault_n）'),
            ('log_storage_failed', 'ログ保存先の空き容量・書き込み権限'),
        ):
            with self.subTest(code=code):
                self.log('manual.jsonl', {'event': 'rc_fault', 'code': code,
                                          'scope': 'central_usb_or_relay', 'reason': 'failed'})
                result, output = self.report()
                self.assertEqual(result, 0)
                self.assertIn(hint, output)
                self.assertNotIn('USBデータケーブル・CDC占有', output)

    def test_dry_failure_reports_unit_and_does_not_assume_run(self):
        values = [0, 0, 21, 15, 0, 0, 1500, 0, 0, 0, 0, 36, 1, 2048]
        self.log('dry/dry.jsonl', {
            'dry_failure': {'stage': 'PREPARE', 'error': 'ID2 READYなし', 't': 2.0,
                            'units': {'2': {'state': [1.875, values], 'hello': None}}},
        }, {'dry_stop_error': {'reason': 'readback timeout'}})
        result, output = self.report()
        self.assertEqual(result, 0)
        self.assertIn('ID2 READYなし', output)
        self.assertIn('ID2 STATE age=125.0 ms / flags=0x24 / validity=0x1 / errors=0x800', output)
        self.assertIn('停止読戻し 未確認（readback timeout）', output)
        self.assertIn('運転開始と運転後の停止読戻しは不明', output)

    def test_old_and_corrupt_logs_do_not_imply_a_stop(self):
        self.log('manual.jsonl', {'event': 'auto_done'}, b'corrupt\n', b'\xff\n',
                 b'{"event":"rc_stop_confirmed","port":"idle","motor_en":0}')
        result, output = self.report()
        self.assertEqual(result, 0)
        self.assertIn('異常イベントの記録なし', output)
        self.assertIn('読取不能行 2件、末尾未完了 あり', output)
        self.assertIn('停止読戻し 不明', output)
        self.assertNotIn('停止読戻し 確認（', output)

    def test_latest_uses_session_datetime_and_reports_path(self):
        auto = self.root / '.local/auto-loop/20261203-124000_route'
        self.log('roundtrip.jsonl', {'event': 'rc_stop_confirmed', 'port': 'idle', 'motor_en': 0}, session=auto)
        self.log('manual.jsonl', {'event': 'old'})
        (self.root / '.local/manual-rc/latest').mkdir()
        result, output = self.report([])
        self.assertEqual(result, 0)
        self.assertIn(f'対象セッション {auto}（自動選択）', output)
        self.assertIn('自動直進運転', output)
        self.assertIn('停止読戻し 確認（port=idle / motor_en=0）', output)

    def test_invalid_stop_or_missing_logs(self):
        result, output = self.report()
        self.assertEqual(result, 1)
        self.assertIn('読取可能な試験ログがありません', output)
        self.log('roundtrip.jsonl', {'event': 'rc_stop_confirmed', 'port': 'both', 'motor_en': 1})
        result, output = self.report()
        self.assertEqual(result, 0)
        self.assertIn('停止読戻し 未確認（port=both / motor_en=1）', output)


if __name__ == '__main__':
    unittest.main()
