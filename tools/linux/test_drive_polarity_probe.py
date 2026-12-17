from types import SimpleNamespace
import itertools
import unittest

import drive_polarity_probe as dp

BASE_SIGN = [-1, -1, 1]          # schema3 posture: ID1/ID2 reach forward via 180 deg
RPM_PER_RAD_S = 73.0             # wire rpm per rad/s of body spin (0.55 rad/s -> ~40 rpm)
DEG_S_PER_RPM = 0.55 * 67.2958 / 40.0


def _state(rpm, steer=0.0):
    arr = [0] * 14
    arr[6] = int(round(steer * 1000))
    arr[8] = int(round(rpm * 1000))
    return (0.0, arr)


class Bench:
    """Rigid-body tangent-spin model: all wheels must share one ground speed.

    reversed_units are mounted 180 deg off. A wheel's ground speed is
    p * base * wire_rpm (p=-1 when reversed). If the wheels' desired ground
    directions disagree the body stalls (friction); otherwise it spins freely.
    """

    def __init__(self, reversed_units=(), blocked=False, steer_settle_s=0.2, crawl=False, crawl_yaw_lies=False):
        self.crawl = crawl
        self.crawl_yaw_lies = crawl_yaw_lies   # ODOM reports the crawl backwards (forces a wrong inference)
        self.p = {u: (-1 if u in reversed_units else 1) for u in (1, 2, 3)}
        self.sign = list(BASE_SIGN)
        self.blocked = blocked
        self.steer_settle_s = steer_settle_s
        self.events = []
        self.ctrl = dp.PolarityProbeController(emit_fn=self.events.append, set_flips_fn=self._set)
        self.yaw = 5.0
        self.v = 0.0                 # body ground rpm-equivalent (+ = +omega direction)
        self.last_omega = None
        self.steer_change_t = 0.0

    def _set(self, flips):
        for u in (1, 2, 3):
            self.sign[u - 1] = BASE_SIGN[u - 1] * (-1 if u in flips else 1)

    def run(self, max_s=20.0, dt=0.01):
        t, twist = 100.0, (0.0, 0.0, 0.0)
        while t < 100.0 + max_s:
            rate = self.v * DEG_S_PER_RPM
            if self.crawl_yaw_lies and getattr(self, "fighting", False):
                rate = -rate
            pose = SimpleNamespace(yaw_deg=self.yaw, yaw_rate_degps=rate, x_mm=0.0, y_mm=0.0)
            twist = self.ctrl.step(t, armed=True, aligned=True, pose=pose)
            if twist is None:
                return True
            omega = twist[2]
            if self.last_omega is None or (omega != 0.0 and self.last_omega != 0.0 and (omega > 0) != (self.last_omega > 0)):
                self.steer_change_t = t          # reversing spin re-steers (180 deg equivalent)
            if omega != 0.0:
                self.last_omega = omega
            b = omega * RPM_PER_RAD_S
            steering = t - self.steer_change_t < self.steer_settle_s
            cmd = {u: self.sign[u - 1] * b for u in (1, 2, 3)}
            dirs = [self.p[u] * BASE_SIGN[u - 1] * self.sign[u - 1] for u in (1, 2, 3)]
            self.fighting = len(set(dirs)) != 1
            if b == 0.0 or steering or self.blocked:
                target = 0.0
            elif len(set(dirs)) == 1:
                target = dirs[0] * b
            else:
                # 2-vs-1: stall, or crawl in the majority direction (run3 2026-12-17)
                target = (sum(dirs) / 3.0) * b if self.crawl else 0.0
            self.v += (target - self.v) * min(1.0, dt / 0.08)
            wire = {u: self.p[u] * BASE_SIGN[u - 1] * self.v for u in (1, 2, 3)}
            if self.fighting and b != 0.0:
                # the odd wheel is held back against its command (run3/run4: ~0 rpm)
                odd = next(u for u in (1, 2, 3) if dirs.count(dirs[u - 1]) == 1)
                wire[odd] = 0.0
            states = {u: _state(wire[u]) for u in (1, 2, 3)}
            rate = {u: (30.0 if steering else 0.0) for u in (1, 2, 3)}
            self.ctrl.observe(t, {u: 0.0 for u in (1, 2, 3)}, rate, cmd, states, pose=pose)
            self.yaw += self.v * DEG_S_PER_RPM * dt
            t += dt
        raise AssertionError("probe did not finish")


class TestDrivePolarityProbe(unittest.TestCase):
    def test_all_8_patterns_resolved_verified_and_returned(self):
        for n in range(4):
            for rev in itertools.combinations((1, 2, 3), n):
                with self.subTest(reversed=rev):
                    b = Bench(reversed_units=rev)
                    self.assertTrue(b.run())
                    self.assertEqual(b.ctrl.flipped_units, sorted(rev))
                    self.assertEqual(b.sign, [BASE_SIGN[u - 1] * (-1 if u in rev else 1) for u in (1, 2, 3)])
                    names = [e["event"] for e in b.events]
                    self.assertIn("polarity_auto_corrected" if rev else "polarity_verified", names)
                    self.assertEqual(names[-1], "polarity_probe_done")
                    self.assertLessEqual(abs(b.events[-1]["dyaw_deg"]), dp.SETTLE_YAW_TOL_DEG)
                    trials = sum(1 for e in b.events if e["event"] == "polarity_trial_start")
                    self.assertLessEqual(trials, 4)

    def test_crawl_inferred_from_first_trial(self):
        for n in (1, 2):
            for rev in itertools.combinations((1, 2, 3), n):
                with self.subTest(reversed=rev):
                    b = Bench(reversed_units=rev, crawl=True)
                    self.assertTrue(b.run())
                    self.assertEqual(b.ctrl.flipped_units, sorted(rev))
                    self.assertTrue(b.ctrl.inferred)
                    trials = sum(1 for e in b.events if e["event"] == "polarity_trial_start")
                    self.assertEqual(trials, 1)

    def test_wrong_inference_falls_back_to_trials(self):
        for rev in ((1,), (2, 3)):
            with self.subTest(reversed=rev):
                b = Bench(reversed_units=rev, crawl=True, crawl_yaw_lies=True)
                self.assertTrue(b.run())
                self.assertEqual(b.ctrl.flipped_units, sorted(rev))
                names = [e["event"] for e in b.events]
                self.assertIn("polarity_inference_rejected", names)
                self.assertEqual(names[-1], "polarity_probe_done")

    def test_infer_from_real_fight_logs(self):
        ctrl = dp.PolarityProbeController()
        ctrl._cmd = {u: -40.4 for u in (1, 2, 3)}
        # run4 2026-12-17 first trial: U1 held at 0 rpm, crawl +6.7 deg/s -> U1 reversed
        odd = ctrl._order_by_slowest({1: [0.01] * 6, 2: [-14.31] * 6, 3: [-12.98] * 6})
        self.assertEqual(odd, 1)
        self.assertEqual(ctrl._infer(odd, [6.73] * 6), ([1], 1.0))
        # run1: stall (+1.8 deg/s) -> no inference, but U1 is tried first
        ctrl = dp.PolarityProbeController()
        ctrl._cmd = {u: -40.4 for u in (1, 2, 3)}
        odd = ctrl._order_by_slowest({1: [-1.4] * 6, 2: [-4.85] * 6, 3: [-5.31] * 6})
        self.assertEqual(odd, 1)
        self.assertIsNone(ctrl._infer(odd, [1.82] * 6))
        self.assertEqual(ctrl.trials[1], (1,))

    def test_install_mutates_the_list_main_uses(self):
        import sys, types
        fp = types.ModuleType("float_profile")

        class FloatStop(RuntimeError):
            pass

        class FloatProfile:
            def apply(self, *a, **k):
                return "base"

            def active_twist(self):
                return None
        fp.FloatStop, fp.FloatProfile = FloatStop, FloatProfile
        cr = types.ModuleType("canable_rc")
        cr.front_posture = lambda data: ([0.0, 0.0, 0.0], [-1, -1, 1])
        cr.load_alignment = lambda path, units: cr.front_posture(None)

        class Link:
            def cycle(self, *a):
                return None
        cr.Link, cr.FloatProfile = Link, FloatProfile
        saved = {k: sys.modules.get(k) for k in ("canable_rc", "float_profile")}
        sys.modules["canable_rc"], sys.modules["float_profile"] = cr, fp
        try:
            probe = dp.install(cache_path=None)
            _, used = cr.load_alignment("x", (1, 2, 3))   # main()'s list
            cr.front_posture(None)                          # spin_headings-style extra call
            probe.set_flips_fn([1])
            self.assertEqual(used, [1, -1, 1])
            probe.set_flips_fn([])
            self.assertEqual(used, [-1, -1, 1])
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_boot_cache_applies_once_per_boot(self):
        import os, sys, tempfile, types
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "pol.json")
        boot = {"id": "boot-A"}

        def fresh_modules():
            fp = types.ModuleType("float_profile")

            class FloatStop(RuntimeError):
                pass

            class FloatProfile:
                def apply(self, *a, **k):
                    return "base"

                def active_twist(self):
                    return None
            fp.FloatStop, fp.FloatProfile = FloatStop, FloatProfile
            cr = types.ModuleType("canable_rc")
            cr.load_alignment = lambda p, u: ([0.0, 0.0, 0.0], [1, -1, -1])

            class Link:
                log = None

                def cycle(self, *a):
                    return None
            cr.Link, cr.FloatProfile = Link, FloatProfile
            return cr, fp

        saved = {k: sys.modules.get(k) for k in ("canable_rc", "float_profile")}
        try:
            # first run of the boot: no cache -> probe runs, result saved on done
            cr, fp = fresh_modules()
            sys.modules["canable_rc"], sys.modules["float_profile"] = cr, fp
            probe = dp.install(cache_path=path, boot_id_fn=lambda: boot["id"])
            _, used = cr.load_alignment("x", (1, 2, 3))
            self.assertEqual(probe.phase, "IDLE")
            probe.set_flips_fn([1])
            probe.flipped_units = [1]
            probe.done_fn([1])
            self.assertEqual(dp.load_cache(path, "boot-A", [1, -1, -1]), [1])
            # second run, same boot: cached flips applied, probe skipped
            cr, fp = fresh_modules()
            sys.modules["canable_rc"], sys.modules["float_profile"] = cr, fp
            probe = dp.install(cache_path=path, boot_id_fn=lambda: boot["id"])
            _, used = cr.load_alignment("x", (1, 2, 3))
            self.assertEqual(probe.phase, "DONE")
            self.assertEqual(used, [-1, -1, -1])
            # after reboot (new boot id) or a different alignment base: probe again
            boot["id"] = "boot-B"
            cr, fp = fresh_modules()
            sys.modules["canable_rc"], sys.modules["float_profile"] = cr, fp
            probe = dp.install(cache_path=path, boot_id_fn=lambda: boot["id"])
            _, used = cr.load_alignment("x", (1, 2, 3))
            self.assertEqual(probe.phase, "IDLE")
            self.assertEqual(used, [1, -1, -1])
            self.assertIsNone(dp.load_cache(path, "boot-A", [1, 1, -1]))
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_blocked_robot_fails_and_restores_signs(self):
        b = Bench(reversed_units=(), blocked=True)
        with self.assertRaisesRegex(RuntimeError, "no trial spun freely"):
            b.run()
        self.assertEqual(b.sign, BASE_SIGN)
        self.assertEqual([r["result"] for r in b.ctrl.trial_results], ["fight"] * 4)

    def test_steering_never_settles_fails(self):
        b = Bench(steer_settle_s=99.0)
        with self.assertRaisesRegex(RuntimeError, "steering did not settle"):
            b.run()

    def test_judge_rejects_inconsistent_wheels(self):
        cmd = {1: 40.0, 2: 40.0, 3: -40.0}
        ok = {1: [38.0] * 6, 2: [37.0] * 6, 3: [-39.0] * 6}
        self.assertEqual(dp.judge_free_spin(ok, cmd, [30.0] * 6, 0.55), "forward")
        self.assertEqual(dp.judge_free_spin(ok, cmd, [-30.0] * 6, 0.55), "reverse")
        against = {u: [-x for x in v] for u, v in ok.items()}
        self.assertIsNone(dp.judge_free_spin(against, cmd, [-30.0] * 6, 0.55))
        crawl = {1: [13.0] * 6, 2: [13.0] * 6, 3: [13.0] * 6}   # 2-vs-1 crawl: U3 dragged backward
        self.assertIsNone(dp.judge_free_spin(crawl, cmd, [10.0] * 6, 0.55))
        stall = {u: [-1.5] * 6 for u in (1, 2, 3)}             # run1 2026-12-17
        self.assertIsNone(dp.judge_free_spin(stall, {u: -40.4 for u in (1, 2, 3)}, [1.8] * 6, 0.55))
        self.assertIsNone(dp.judge_free_spin({1: [38.0] * 6, 2: [38.0] * 6, 3: []}, cmd, [30.0] * 6, 0.55))

    def test_resolve_flips(self):
        self.assertEqual(dp.resolve_flips((), "forward"), [])
        self.assertEqual(dp.resolve_flips((), "reverse"), [1, 2, 3])
        self.assertEqual(dp.resolve_flips((2,), "forward"), [2])
        self.assertEqual(dp.resolve_flips((2,), "reverse"), [1, 3])


if __name__ == "__main__":
    unittest.main()
