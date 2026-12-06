"""Exercise the ground profile and the runner boundary with a local fixture."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ground_session as ground


class GroundPlanTest(unittest.TestCase):
    def test_translate_direction_matches_wheel_sign_and_steering(self):
        directions = {
            "forward": (20, 0), "backward": (-20, 0),
            "left": (20, 90), "right": (20, -90),
            "forward_left": (20, 45), "forward_right": (20, -45),
            "backward_left": (-20, -45), "backward_right": (-20, 45),
        }
        for direction, (rpm, degrees) in directions.items():
            with self.subTest(direction=direction):
                plan, cap = ground.build_ground_plan(dict(
                    motion="translate", direction=direction, rpm=20, seconds=3,
                ))
                drive, rest = plan["steps"][-2:]
                self.assertEqual(drive, dict(kind="drive", rpm=rpm, deg=degrees, seconds=3))
                self.assertEqual(rest, dict(kind="rest", seconds=2))
                self.assertEqual(plan["steps"][:-2], [
                    dict(kind="steer", deg=degrees, seconds=1.5),
                ] if degrees else [])
                self.assertEqual((cap, plan["max_yaw_deg"]), (20, 10))

    def test_spin_sign_cap_and_odometry_guard(self):
        for direction, rpm in (("left", -40), ("right", 40)):
            with self.subTest(direction=direction):
                # A long request remains a time limit. The measured yaw guard
                # can stop it before the requested duration elapses.
                plan, cap = ground.build_ground_plan(dict(
                    motion="spin", direction=direction, rpm=40, seconds=20,
                ))
                self.assertEqual(plan["steps"][0], dict(kind="spin", rpm=rpm, seconds=20))
                self.assertEqual((cap, plan["max_yaw_deg"], plan["max_travel_m"]), (40, 120, 0.4))

        for options in (dict(rpm=5), dict(rpm=41), dict(seconds=20.01),
                        dict(wheel_cap_rpm=60), dict(rpm=6, wheel_cap_rpm=40)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                request = dict(motion="spin", direction="left", rpm=40, seconds=3)
                ground.build_ground_plan({**request, **options})

        with self.assertRaises(ValueError):
            ground.build_ground_plan(dict(motion="translate", direction="forward", rpm=100, seconds=20))

    def test_map_sweep_steps_default_spin_and_guards(self):
        kinds = ["spin", "rest", "steer", "drive", "rest", "spin", "rest", "steer", "drive", "rest"]
        for direction, sign in (("forward", 1), ("backward", -1)):
            for spin_direction, spin_sign in ((None, -1), ("left", -1), ("right", 1)):
                with self.subTest(direction=direction, spin_direction=spin_direction):
                    request = dict(motion="map_sweep", direction=direction, rpm=20, seconds=5)
                    if spin_direction:
                        request["spin_direction"] = spin_direction
                    plan, cap = ground.build_ground_plan(request)
                    steps = plan["steps"]
                    self.assertEqual([step["kind"] for step in steps], kinds)
                    omega = math.degrees(30.0 * ground.MM_PER_RPM_S / 250)
                    spin_seconds = round(360.0 / omega + 0.15, 3)
                    spin = dict(kind="spin", rpm=spin_sign * 30.0, seconds=spin_seconds)
                    self.assertEqual(steps[0], spin)
                    self.assertEqual(steps[5], spin)
                    self.assertLessEqual(spin_seconds, 20.0)
                    for index in (2, 7):
                        self.assertEqual(steps[index], dict(kind="steer", deg=0, seconds=1.5))
                    self.assertEqual(steps[1], dict(kind="rest", seconds=1.0))
                    self.assertEqual(steps[6], dict(kind="rest", seconds=1.0))
                    self.assertEqual(steps[3], dict(kind="drive", rpm=sign * 20, deg=0, seconds=5))
                    self.assertEqual(steps[4], dict(kind="rest", seconds=1.5))
                    self.assertEqual(steps[8], dict(kind="drive", rpm=-sign * 20, deg=0, seconds=5))
                    self.assertEqual(steps[9], dict(kind="rest", seconds=2.0))
                    self.assertEqual(cap, 30)
                    self.assertGreaterEqual(cap, max(20, 30.0))
                    self.assertGreaterEqual(30.0 / cap, 0.3)
                    travel = 20 / 60 * 2 * math.pi * 0.0325 * 5
                    self.assertEqual(plan["max_travel_m"],
                                     min(2.0, math.ceil(max(0.4, travel) * 1000) / 1000))
                    self.assertEqual(plan["max_yaw_deg"], 180)

        # Cap follows the larger of translation and spin RPM.
        plan, cap = ground.build_ground_plan(dict(motion="map_sweep", direction="forward",
                                                  rpm=40, seconds=3, spin_rpm=24))
        self.assertEqual(cap, 40)
        plan, cap = ground.build_ground_plan(dict(motion="map_sweep", direction="forward",
                                                  rpm=6, seconds=3, spin_rpm=40, wheel_cap_rpm=40))
        self.assertEqual((cap, plan["max_travel_m"]), (40, 0.4))
        # The slowest permitted spin still completes one turn within 20 s.
        plan, _ = ground.build_ground_plan(dict(motion="map_sweep", direction="forward",
                                                rpm=20, seconds=3, spin_rpm=24))
        self.assertLessEqual(plan["steps"][0]["seconds"], 20.0)
        # The nominal one-way travel is capped at 2.0 m.
        plan, _ = ground.build_ground_plan(dict(motion="map_sweep", direction="forward",
                                                rpm=40, seconds=14.6))
        travel = 40 / 60 * 2 * math.pi * 0.0325 * 14.6
        self.assertEqual(plan["max_travel_m"], math.ceil(travel * 1000) / 1000)
        self.assertLessEqual(plan["max_travel_m"], 2.0)

        base = dict(motion="map_sweep", direction="forward", rpm=20, seconds=3)
        for options in (dict(direction="left"), dict(direction=None), dict(rpm=5), dict(rpm=41),
                        dict(rpm="20"), dict(seconds=0.4), dict(seconds=20.01),
                        dict(rpm=40, seconds=20), dict(spin_rpm=23), dict(spin_rpm=41),
                        dict(spin_rpm=True), dict(spin_rpm=None), dict(spin_direction="up"),
                        dict(spin_direction=None), dict(wheel_cap_rpm=20), dict(wheel_cap_rpm=60),
                        dict(wheel_cap_rpm=30.0), dict(rpm=40, spin_rpm=30, wheel_cap_rpm=30)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                ground.build_ground_plan({**base, **options})

        # A turn that cannot finish within 20 s is rejected instead of truncated.
        with patch.object(ground, "MODULE_RADIUS_M", 0.4), self.assertRaisesRegex(ValueError, "20秒"):
            ground.build_ground_plan({**base, "spin_rpm": 24})


class GroundSessionTest(unittest.TestCase):
    def test_legacy_or_count_capable_runner_persists_outcome_and_readback(self):
        cases = (
            ("completed", "float profile completed", 0, True, True),
            ("stopped", "DualSense Circle pressed", 0, True, False),
            ("stopped", "grounded body left bounds", 1, True, True),
            ("unknown", "float profile completed", 0, False, False),
            ("unknown", None, 1, True, False),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, tools, device = self._fixture(root)
            commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            readback = ground.READBACK.replace("import serial", "import fixture_serial as serial")
            readback = readback.replace("Path('/dev/serial/by-id')", f"Path({str(device.parent)!r})")
            script = ground.LAUNCH.replace(ground.READBACK, readback)
            environment = {"PYTHONPATH": str(tools)}
            for index, (expected, reason, status, idle, counts_supported) in enumerate(cases):
                with self.subTest(expected=expected, reason=reason, idle=idle, counts_supported=counts_supported):
                    self._install_runner(tools, counts_supported, reason, status)
                    device.write_text(json.dumps(dict(monitor=2, port="idle" if idle else "rc",
                                                      motor_en=0 if idle else 1)) + "\n")
                    run_dir = root / f"run-{index}"
                    logs = []
                    request = dict(
                        motion="translate", direction="forward", rpm=20, seconds=3,
                        host="", repo=str(repo), body="上半身なし", drive_tag="dffe3202",
                        run_dir=str(run_dir),
                    )
                    with patch.object(ground, "LAUNCH", script), patch.dict(os.environ, environment):
                        result = ground.run_ground(request, logs.append)
                    self.assertEqual(result["outcome"], expected, logs)
                    self.assertEqual(result["stop_reason"], reason or "manual_end が取得できませんでした")
                    self.assertEqual(result["exit_code"], status)
                    self.assertEqual(result["idle_verified"], idle)
                    self.assertEqual(result["odom"]["encoder_counts_requested"], counts_supported)
                    self.assertEqual(result["odom"]["encoder_samples"], int(counts_supported))
                    self.assertEqual(result["odom"]["first_pose"]["sequence"], 42)
                    self.assertEqual(result["odom"]["last_pose"]["sequence"], 43)
                    self.assertTrue((run_dir / "dry/dry.jsonl").is_file())
                    self.assertTrue((run_dir / "manual.jsonl").is_file())
                    self.assertFalse((run_dir / "private.txt").exists())
                    self.assertFalse(list((repo / ".local/simsync").glob("ground-plan-*.json")))
                    self.assertEqual(json.loads((run_dir / "session.json").read_text()), result)
                    alignment = ".local/firmware/config/canable-rc-alignment.json"
                    self.assertEqual(result["provenance"]["sha256"][alignment],
                                     sha256((repo / alignment).read_bytes()).hexdigest())
                    self.assertEqual(result["provenance"]["commit"], commit)

    @staticmethod
    def _fixture(root):
        repo = root / "control checkout with spaces"
        tools = repo / "tools/linux"
        tools.mkdir(parents=True)
        venv = repo / ".venv/bin"
        venv.mkdir(parents=True)
        (venv / "python").symlink_to(sys.executable)
        alignment = repo / ".local/firmware/config/canable-rc-alignment.json"
        alignment.parent.mkdir(parents=True)
        alignment.write_text('{"drive_polarity":{"1":1,"2":-1,"3":1}}')
        device = root / "mock-dev/by-id/fixture-Central_V2"
        device.parent.mkdir(parents=True)
        (tools / "fixture_serial.py").write_text(
            'def Serial(port, *args, **kwargs):\n    return open(port, "rb")\n'
        )
        (tools / "float_profile.py").write_text(
            'import json\n'
            'def load_profile(path, cap, grounded):\n'
            '    with open(path) as stream:\n'
            '        source = json.load(stream)\n'
            '    assert source["steps"][0]["kind"] == "drive" and cap == 20 and grounded\n'
        )
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture",
                        "-c", "user.email=fixture@example.invalid", "commit", "--quiet",
                        "--allow-empty", "-m", "Fixture"], check=True)
        return repo, tools, device

    @staticmethod
    def _install_runner(tools, counts_supported, reason, status):
        records = [
            {"odom_rec": {"id": "0x304", "boot": 5, "sequence": 42}},
            {"odom_rec": {"id": "0x304", "boot": 5, "sequence": 43}},
            {"event": "later_unrelated_event", "reason": "ignore"},
        ]
        if reason is not None:
            records.insert(2, {"event": "manual_end", "reason": reason})
        if counts_supported:
            records.insert(1, {"odom_rec": {"id": "0x344"}})
        lines = " ".join(shlex.quote(json.dumps(record)) for record in records)
        launcher = tools / "float_bench_session.sh"
        launcher.write_text(f"""#!/bin/bash
set -eu
# --grounded-profile {"--odom-counts" if counts_supported else ""}
test "$1" = 20
test "$3" = dffe3202
test "$4" = grounded
test "$5" = '上半身なし'
test "$ODOM_COUNTS" = {int(counts_supported)}
mkdir -p .local/manual-rc
run=$(mktemp -d ".local/manual-rc/20261203-010203-grounded-XXXXXX")
mkdir "$run/dry"
echo "== float bench logs: $run"
printf '%s\\n' {lines} > "$run/manual.jsonl"
printf '%s\\n' '{{}}' > "$run/dry/dry.jsonl"
touch "$run/private.txt"
exit {status}
""")
        launcher.chmod(0o700)


if __name__ == "__main__":
    unittest.main()
