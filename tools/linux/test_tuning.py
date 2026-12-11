import contextlib
import io
import json
import os
import re
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tuning

ROOT = Path(__file__).resolve().parents[2]
BASE = dict(schema=tuning.SCHEMA, name='t', drive_tag='a9ee42c4', args=dict(central_v2=True, units=[1, 2, 3]))


class ProfileTest(unittest.TestCase):
    def test_example_profiles_validate(self):
        for path in sorted((ROOT / 'tools/linux/profiles').glob('*.json')):
            with self.subTest(path=path.name):
                tuning.load(path)

    def test_rejects_unknown_names_ranges_and_sections(self):
        for bad, message in [
            (dict(BASE, runner={'nope': 1}), 'unknown runner'),
            (dict(BASE, drive={'steer_max_rpm': 91}), 'outside'),
            (dict(BASE, drive={'angle_kp': float('nan')}), 'finite'),
            (dict(BASE, bridge={'steer_rate_dps': 'fast'}), 'finite'),
            (dict(BASE, extra=1), 'unknown profile sections'),
            (dict(BASE, heading_hold={'kp': 1}), 'needs exactly'),
            (dict(BASE, args={'output': 'x'}), 'launcher'),
            (dict(BASE, args={'tag': 'deadbeef'}), 'disagrees'),
            (dict(BASE, drive_tag='A9EE42C4'), 'lowercase'),
        ]:
            with self.subTest(message=message), self.assertRaisesRegex(tuning.ProfileError, message):
                tuning.validate(bad)

    def test_bridge_ranges_come_from_the_library_when_given(self):
        profile = dict(BASE, bridge={'steer_rate_dps': 600})
        tuning.validate(profile)
        with self.assertRaisesRegex(tuning.ProfileError, 'outside'):
            tuning.validate(profile, {'steer_rate_dps': (30, 520)})

    def test_overrides_and_argv(self):
        profile = tuning.with_overrides(BASE, ['drive.steer_accel_ff=1.2', 'args.central_v2_wheel_rpm=300',
                                               'args.central_v2=false', 'runner.manual_ramp.accel_rpm_s=500'])
        self.assertEqual(profile['drive'], {'steer_accel_ff': 1.2})
        self.assertEqual(profile['runner'], {'manual_ramp.accel_rpm_s': 500})
        self.assertEqual(tuning.argv(profile['args']), ['--units', '1', '2', '3', '--central-v2-wheel-rpm', '300'])
        self.assertNotIn('drive', BASE)  # the loaded profile is not modified
        removed = tuning.with_overrides(profile, ['drive.steer_accel_ff=null'])
        self.assertEqual(removed['drive'], {})
        for bad in ('drive_tag.x=1', 'drive=1', 'bogus.x=1'):
            with self.assertRaises(tuning.ProfileError):
                tuning.with_overrides(BASE, [bad])
        self.assertEqual(tuning.sha256(profile), tuning.sha256(json.loads(json.dumps(profile))))

    def test_runner_settings_are_applied_to_classes_and_modules(self):
        import canable_rc
        import float_profile
        saved = (canable_rc.ManualWheelRamp.ACCEL_RPM_S, float_profile.BRAKE_CREEP_RPM)
        try:
            changed = tuning.apply_runner(dict(BASE, runner={'manual_ramp.accel_rpm_s': 250,
                                                             'float_profile.brake_creep_rpm': 8}),
                                          {'canable_rc': canable_rc, 'float_profile': float_profile})
            self.assertEqual(changed['manual_ramp.accel_rpm_s'], [saved[0], 250.0])
            ramp = canable_rc.ManualWheelRamp()
            self.assertEqual(ramp.update(600, 600, 0, .02, permitted=True), 5)  # 250 rpm/s x 20 ms
            self.assertEqual(float_profile.BRAKE_CREEP_RPM, 8)
        finally:
            canable_rc.ManualWheelRamp.ACCEL_RPM_S, float_profile.BRAKE_CREEP_RPM = saved

    def test_every_runner_setting_exists(self):
        import canable_rc
        import float_profile
        modules = {'canable_rc': canable_rc, 'float_profile': float_profile}
        for name, (module, owner, attr, lo, hi) in tuning.RUNNER.items():
            target = modules[module] if owner is None else getattr(modules[module], owner)
            with self.subTest(name=name):
                self.assertTrue(lo <= getattr(target, attr) <= hi)


class FirmwareTableTest(unittest.TestCase):
    """The Python names must address the same ids and ranges as drive_rc.c."""

    def test_drive_ids_and_ranges_match_firmware(self):
        header = (ROOT / 'firmware/include/control/drive_rc.h').read_text()
        source = (ROOT / 'firmware/src/control/drive_rc.c').read_text()
        enum = re.search(r'DRIVE_RC_P_ANGLE_KP = 1,(.*?)};', header, re.S).group(0)
        ids = {name: i + 1 for i, name in enumerate(re.findall(r'DRIVE_RC_P_(\w+)', enum))}
        ranges = {name: (float(lo.rstrip('f')), float(hi.rstrip('f'))) for name, lo, hi in
                  re.findall(r'\[DRIVE_RC_P_(\w+)\]=\{([-.\w]+),([-.\w]+)\}', source)}
        self.assertEqual(len(ids), len(tuning.DRIVE))
        firmware = {ids[name]: ranges[name] for name in ids}
        python = {ident: (float(lo), float(hi)) for ident, lo, hi in tuning.DRIVE.values()}
        self.assertEqual(firmware, python)
        self.assertIn(f'DRIVE_RC_PARAM_COUNT = {len(ids) + 1}', header)

    def test_digest_matches_firmware(self):
        # drive_rc_test prints digest(steer_accel_ff=1.5)=4eee442d; empty set = FNV basis.
        self.assertEqual(tuning.drive_digest({}), 2166136261)
        self.assertEqual(tuning.drive_digest({5: 1.5}), 0x4eee442d)
        self.assertEqual(tuning.drive_digest(tuning.drive_overrides(dict(BASE, drive={'steer_accel_ff': 1.5}))),
                         0x4eee442d)

    def test_frame_layout(self):
        frame = tuning.param_frame(0x1122334455667788, 9, 5, 1.5)
        self.assertEqual(len(frame), 32)
        self.assertEqual(struct.unpack_from('<I', frame, 28)[0], tuning.PARAM_MAGIC)
        self.assertEqual(frame[28:32], b'PRM1')
        ack = struct.pack('<QIHBBfIII', 7, 9, 5, 0, 1, 1.5, 0x4eee442d, 0xa9ee42c4, tuning.PARAM_ACK_MAGIC)
        self.assertEqual(ack[28:32], b'PRA1')
        self.assertEqual(tuning.parse_param_ack(ack)['build_tag'], 'a9ee42c4')
        self.assertIsNone(tuning.parse_param_ack(ack[:28] + b'XXXX'))


class FakeNode:
    """Python model of drive_rc_param_frame for host tests of apply_drive."""

    def __init__(self, boot, supported=True, busy_polls=0, drop_first=False):
        self.boot, self.supported, self.busy_polls, self.drop_first = boot, supported, busy_polls, drop_first
        self.params, self.frames = {}, 0

    def receive(self, data):
        boot, seq, ident, _r, value, _a, _b, magic = struct.unpack('<QIHHfIII', data)
        assert magic == tuning.PARAM_MAGIC
        if not self.supported:
            return None
        self.frames += 1
        if self.drop_first and self.frames == 1:
            return None
        status = 0
        if boot != self.boot:
            status = 4
        elif ident and self.busy_polls > 0:
            status = 3
        elif ident == tuning.PARAM_CLEAR:
            self.params.clear()
        elif ident:
            lo, hi = next((lo, hi) for i, lo, hi in tuning.DRIVE.values() if i == ident)
            if lo <= value <= hi:
                self.params[ident] = value
            else:
                status = 2
        value = self.params.get(ident, float('nan'))
        return struct.pack('<QIHBBfIII', self.boot, seq, ident, status, len(self.params), value,
                           tuning.drive_digest(self.params), 0x12345678, tuning.PARAM_ACK_MAGIC)


class FakeLink:
    def __init__(self, nodes):
        self.nodes, self.boots = nodes, {u: n.boot for u, n in nodes.items()}
        self.param_acks, self.pending, self.sent = {}, [], []
        self.tag = 0x12345678
        self.hello = {u: (n.boot, self.tag, 2, 1) for u, n in nodes.items()}

    def send(self, ident, data):
        self.sent.append(ident)
        reply = self.nodes[ident - 0x410].receive(data)
        if reply is not None:
            self.pending.append((ident - 0x410, reply))

    def poll(self, wait=0, predicate=None):
        for node in self.nodes.values():
            node.busy_polls = max(0, node.busy_polls - 1)
        while self.pending:
            unit, data = self.pending.pop(0)
            self.param_acks[unit] = tuning.parse_param_ack(data)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += .001
        return self.t


class ApplyDriveTest(unittest.TestCase):
    profile = dict(BASE, drive={'steer_accel_ff': 1.2, 'drive_coulomb_ff': 450})

    def test_clears_writes_and_verifies_every_unit(self):
        nodes = {u: FakeNode(100 + u) for u in (1, 2, 3)}
        nodes[2].params = {1: 9.0}  # stale override from an earlier session
        result = tuning.apply_drive(FakeLink(nodes), [1, 2, 3], self.profile, clock=FakeClock())
        expected = f'{tuning.drive_digest(tuning.drive_overrides(self.profile)):08x}'
        for unit in (1, 2, 3):
            self.assertEqual(result[unit], dict(digest=expected, count=2, build_tag='12345678'))
            self.assertEqual(nodes[unit].params, {5: tuning.f32(1.2), 15: 450.0})

    def test_profile_without_drive_section_clears_stale_overrides(self):
        nodes = {1: FakeNode(1)}
        nodes[1].params = {5: 3.0}
        result = tuning.apply_drive(FakeLink(nodes), [1], dict(BASE), clock=FakeClock())
        self.assertEqual((nodes[1].params, result[1]['count']), ({}, 0))

    def test_old_image_is_accepted_only_without_drive_overrides(self):
        nodes = {1: FakeNode(1, supported=False)}
        link = FakeLink(nodes)
        link.tag = int(BASE['drive_tag'], 16)
        link.hello[1] = (1, link.tag, 2, 1)
        self.assertEqual(tuning.apply_drive(link, [1], {}, clock=FakeClock()), {1: None})
        with self.assertRaisesRegex(tuning.DriveParamError, 'lacks runtime tuning'):
            tuning.apply_drive(link, [1], self.profile, clock=FakeClock())
        self.assertEqual(link.sent, [])

    def test_late_legacy_hello_ends_clear_retries(self):
        link = FakeLink({1: FakeNode(1, supported=False)})
        link.tag = int(BASE['drive_tag'], 16)
        link.hello.clear()
        polls = 0

        def deliver_hello(_wait, _predicate):
            nonlocal polls
            polls += 1
            if polls == 2:
                link.hello[1] = (2, link.tag, 2, 1)  # Previous boot must not stop retries.
            if polls == 3:
                link.hello[1] = (1, link.tag, 2, 1)

        with patch.object(link, 'poll', side_effect=deliver_hello):
            self.assertEqual(tuning.apply_drive(link, [1], {}, clock=FakeClock()), {1: None})
        self.assertEqual((polls, link.sent), (3, [0x411]))

    def test_missing_clear_ack_requires_matching_legacy_hello(self):
        node = FakeNode(1, supported=False)
        node.params = {5: 3.0}
        legacy_tag = int(BASE['drive_tag'], 16)
        link = FakeLink({1: node})
        for tag, hello in [
            (link.tag, link.hello[1]),                    # Unknown build, even with valid HELLO.
            (legacy_tag, None),                          # No identity received.
            (legacy_tag, (2, legacy_tag, 2, 1)),         # HELLO from an earlier boot.
            (link.tag, (1, legacy_tag, 2, 1)),           # Expected tag differs.
        ]:
            with self.subTest(tag=tag, hello=hello):
                link.tag, link.hello[1] = tag, hello
                link.sent.clear()
                with self.assertRaisesRegex(tuning.DriveParamError, 'clear not acknowledged'):
                    tuning.apply_drive(link, [1], BASE, clock=FakeClock())
                self.assertEqual(link.sent, [0x411] * 4)

    def test_empty_digest_must_be_verified_after_clear(self):
        node = FakeNode(1)
        receive = node.receive

        def wrong_digest(data):
            reply = bytearray(receive(data))
            if struct.unpack_from('<H', data, 12)[0] == 0:
                struct.pack_into('<I', reply, 20, tuning.drive_digest({5: 3.0}))
            return reply

        node.receive = wrong_digest
        with self.assertRaisesRegex(tuning.DriveParamError, 'digest mismatch'):
            tuning.apply_drive(FakeLink({1: node}), [1], BASE, clock=FakeClock())

    def test_rejects_ack_from_wrong_boot(self):
        node = FakeNode(1)
        receive = node.receive

        def wrong_boot(data):
            reply = bytearray(receive(data))
            struct.pack_into('<Q', reply, 0, 99)
            return reply

        node.receive = wrong_boot
        with self.assertRaisesRegex(tuning.DriveParamError, 'clear not acknowledged'):
            tuning.apply_drive(FakeLink({1: node}), [1], BASE, clock=FakeClock())

    def test_lost_frame_is_resent_and_busy_node_is_waited_for(self):
        nodes = {1: FakeNode(1, drop_first=True, busy_polls=30)}
        result = tuning.apply_drive(FakeLink(nodes), [1], self.profile, clock=FakeClock())
        self.assertEqual(result[1]['count'], 2)

    def test_refusal_is_an_error(self):
        nodes = {1: FakeNode(1, busy_polls=10 ** 9)}
        with self.assertRaisesRegex(tuning.DriveParamError, 'busy'):
            tuning.apply_drive(FakeLink(nodes), [1], self.profile, clock=FakeClock(), busy_wait_s=.05)

    def test_missing_state_is_an_error(self):
        link = FakeLink({1: FakeNode(1)})
        link.boots = {}
        with self.assertRaisesRegex(tuning.DriveParamError, 'STATE'):
            tuning.apply_drive(link, [1], self.profile, clock=FakeClock())


class ProfileLaunchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile_path = self.root / 'test.json'

    def save_profile(self):
        profile = dict(BASE, launcher={'compress': False})
        self.profile_path.write_text(json.dumps(profile))
        return profile

    def test_runner_logs_profile_name(self):
        import canable_rc

        profile = self.save_profile()
        out = self.root / 'can.jsonl'
        with (patch.object(canable_rc, 'Link'), patch.object(canable_rc, 'PolledReader'),
              patch.object(canable_rc, 'next_boot', return_value=1),
              patch.object(canable_rc, 'time') as clock, contextlib.redirect_stdout(io.StringIO())):
            clock.monotonic.side_effect = [0, 0, 2]  # startup, event time, elapsed monitor window
            canable_rc.main(['--tag', BASE['drive_tag'], '--profile', str(self.profile_path),
                             '--output', str(out), '--port', 'mock', '--seconds', '1'])
        event, = map(json.loads, out.read_text().splitlines())
        self.assertEqual((event['event'], event['name'], event['sha256']),
                         ('test_profile', profile['name'], tuning.sha256(profile)))

    def test_check_overrides_disabled_dry_check_without_starting_runner(self):
        import run_profile

        profile = self.save_profile()
        profile['launcher']['dry_check'] = False
        self.profile_path.write_text(json.dumps(profile))
        with (patch.object(run_profile, 'ROOT', self.root), patch.object(run_profile, 'RUNS', self.root / 'runs'),
              patch.object(run_profile.subprocess, 'run') as run, patch.object(run_profile.subprocess, 'Popen') as launch,
              patch.object(run_profile, 'git', return_value=None), patch.object(run_profile.time, 'sleep'),
              contextlib.redirect_stdout(io.StringIO())):
            run.return_value.returncode = 1  # pgrep: no active runner
            self.assertEqual(run_profile.main([str(self.profile_path), '--check']), 0)
        invoked = [Path(item.args[0][0]).name for item in run.call_args_list]
        self.assertIn('central_v2_restart.sh', invoked)
        checks = [item for item in run.call_args_list if any(
            arg.endswith('/central_v2_dry_check.py') for arg in item.args[0])]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0].args[0][-2:], ['--drive-tag', BASE['drive_tag']])
        launch.assert_not_called()

    def test_builtin_name_and_explicit_path_precedence(self):
        import run_profile

        self.save_profile()
        builtins = self.root / 'profiles'
        builtins.mkdir()
        (builtins / 'test.json').write_text(self.profile_path.read_text())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        with patch.object(run_profile, 'PROFILES', builtins):
            for path in ('test', 'test.json'):
                with self.subTest(path=path), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(run_profile.main([path, '--dry-run']), 0)
                    self.assertIn('"name": "t"', out.getvalue())
            Path('test').write_text(json.dumps(dict(self.save_profile(), name='local')))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(run_profile.main(['test', '--dry-run']), 0)
                self.assertIn('"name": "local"', out.getvalue())
            with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                run_profile.main(['missing', '--dry-run'])
            self.assertIn('missing:', err.getvalue())

    def test_check_and_dry_run_are_mutually_exclusive(self):
        import run_profile

        with (patch.object(run_profile.subprocess, 'run') as run, contextlib.redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as exit_context):
            run_profile.main([str(self.profile_path), '--check', '--dry-run'])
        self.assertEqual(exit_context.exception.code, 2)
        run.assert_not_called()

    def test_preflight_rejects_invalid_profiles_before_any_subprocess(self):
        import run_profile

        cases = [
            ('args.no_such_flag=false', 'unknown runner option args.no_such_flag'),
            ('args.odom_yaw_sign=0', 'invalid choice'),
            ('args.seconds=true', 'requires a value'),
            ('args.odom_counts=true', '--odom-counts requires --central-v2'),
            ('bridge.steer_rate_dps=999', 'outside'),
        ]
        for dry_run in ([], ['--dry-run']):
            for override, error in cases:
                with self.subTest(dry_run=dry_run, override=override):
                    self.save_profile()
                    args = [str(self.profile_path), '--set', override, *dry_run]
                    if override == 'args.odom_counts=true':
                        args += ['--set', 'args.central_v2=false']
                    with (patch.object(run_profile.subprocess, 'run') as run, contextlib.redirect_stderr(io.StringIO()) as err,
                          self.assertRaises(SystemExit) as exit_context):
                        run_profile.main(args)
                    self.assertEqual(exit_context.exception.code, 2)
                    self.assertIn(error, err.getvalue())
                    run.assert_not_called()


class BridgeTest(unittest.TestCase):
    def test_bridge_tuning_through_ctypes(self):
        from canable_rc import Bridge
        bridge = Bridge(1)
        self.addCleanup(bridge.close)
        ranges = bridge.tuning_ranges(tuning.BRIDGE)
        self.assertEqual(set(ranges), set(tuning.BRIDGE))
        snapshot = tuning.apply_bridge(dict(BASE, bridge={'steer_rate_dps': 300}), bridge)
        self.assertEqual(snapshot['steer_rate_dps'], 300)
        self.assertEqual(snapshot['wheel_accel_rpm_s'], 1000)
        with self.assertRaisesRegex(tuning.ProfileError, 'refused'):
            tuning.apply_bridge(dict(BASE, bridge={'steer_rate_dps': 999}), bridge)


class LogioTest(unittest.TestCase):
    @unittest.skipUnless(__import__('logio').available(), 'zstandard not installed (.venv/bin/pip install zstandard)')
    def test_zst_roundtrip_resolve_truncation_and_compress(self):
        import logio
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            lines = [json.dumps(dict(t=i, id='0x2b1', data='00' * 64)) + '\n' for i in range(5000)]
            with logio.open_writer(tmp / 'manual.jsonl.zst') as out:
                for line in lines:
                    out.write(line)
                    out.flush()
            self.assertEqual(logio.resolve(tmp / 'manual.jsonl'), tmp / 'manual.jsonl.zst')
            self.assertTrue(logio.exists(tmp / 'manual.jsonl'))
            self.assertEqual(logio.read_text(tmp / 'manual.jsonl'), ''.join(lines))
            self.assertLess((tmp / 'manual.jsonl.zst').stat().st_size, len(''.join(lines)) / 10)
            data = (tmp / 'manual.jsonl.zst').read_bytes()
            (tmp / 'cut.jsonl.zst').write_bytes(data[:len(data) * 2 // 3])
            text = logio.read_text(tmp / 'cut.jsonl.zst')
            self.assertTrue(''.join(lines).startswith(text))
            with self.assertRaises(FileExistsError):
                logio.open_writer(tmp / 'manual.jsonl.zst')
            (tmp / 'plain.jsonl').write_text(''.join(lines))
            dst = logio.compress_file(tmp / 'plain.jsonl', remove=True)
            self.assertFalse((tmp / 'plain.jsonl').exists())
            self.assertEqual(logio.read_text(tmp / 'plain.jsonl'), ''.join(lines))
            self.assertEqual(logio.logical_name(dst), 'plain.jsonl')
            self.assertEqual(logio.sha256(dst), logio.sha256(tmp / 'manual.jsonl.zst'))


if __name__ == '__main__':
    unittest.main()
