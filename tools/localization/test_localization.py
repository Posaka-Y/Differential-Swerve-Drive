import math
import struct
from types import SimpleNamespace
import unittest
import zlib

import numpy as np

from simulation.isaac_sim.course_map import CourseMap
from tools.odom.sensor_v2 import Decoder

from .adapters import f405_pose, laser_scan
from .supervision import Arrival, ArrivalLimits
from .core import LossLimits, GridMatcher, Localizer, Match, Odom, Pose, Scan


GENERATION = (1, 0, 5)


def fixture(*, corridor=False, filter="ekf"):
    occupied = np.zeros((200, 400), dtype=bool)
    occupied[20, :] = occupied[160, :] = True
    if not corridor:
        occupied[20:161, 40] = occupied[20:161, 370] = True
        occupied[110:161, 220:224] = True
    mount = Pose(.12, -.27, math.radians(8))
    course = CourseMap(occupied, ~occupied, (-4., -2.), .02, (0., 0., 0.),
                       (mount.x, mount.y, math.degrees(mount.yaw)))
    return Localizer(GridMatcher(occupied, ~occupied, course.origin, course.resolution), mount, filter=filter), course


def ray_scan(course, start=0., increment=0., trajectory=lambda stamp: (0., 0., 0.)):
    angles = np.linspace(-2.35, 2.35, 361)
    if increment:
        ranges = np.array([course.scan(trajectory(start + i * increment), angles[i:i + 1])[0]
                           for i in range(len(angles))])
    else:
        ranges = course.scan(trajectory(start), angles)
    return Scan(start, angles[0], angles[1] - angles[0], increment, .08, 6., ranges)


class SupervisionTest(unittest.TestCase):
    origin = Pose(0., 0., 0.)

    def test_no_map_and_stale_odom_recovers(self):
        loc = Localizer(None, self.origin)
        loc.initialize(Odom(0., GENERATION, self.origin), self.origin)
        for i in range(1, 201):
            loc.add_odom(Odom(i / 100, GENERATION, Pose(i, 0., i)))
        self.assertEqual(loc.estimate(2.).status, "odom_only")
        self.assertEqual(loc.estimate(2.11).status, "odom_unavailable")
        loc.add_odom(Odom(2.12, GENERATION, self.origin))
        self.assertEqual(loc.estimate(2.12).status, "odom_only")

    def test_time_distance_turn_and_reseed(self):
        for step in (Pose(.2, 0., 0.), Pose(0., 0., .2), self.origin):
            loc, course = fixture()
            loc.initialize(Odom(0., GENERATION, self.origin), self.origin)
            self.assertEqual(loc.match_scan(ray_scan(course), 0.).reason, "accepted")
            states = []
            for i in range(1, 161):
                pose = step if i % 2 else self.origin
                loc.add_odom(Odom(i / 100, GENERATION, pose))
                states.append(loc.estimate(i / 100).status)
            if step == self.origin:
                # Elapsed time without motion degrades but never latches LOST.
                self.assertEqual(states[40], "degraded")
                self.assertEqual(states[159], "degraded")
                continue
            self.assertEqual(states[4], "degraded")
            self.assertEqual(states[9], "lost")
            self.assertEqual(loc.match_scan(ray_scan(course, 1.6), 1.6).reason, "lost")
            loc.initialize(Odom(1.6, GENERATION, self.origin), self.origin)
            self.assertEqual(loc.match_scan(ray_scan(course, 1.6), 1.6).reason, "accepted")

    def test_consecutive_contradictions(self):
        loc, course = fixture()
        loc.initialize(Odom(0., GENERATION, self.origin), self.origin)
        loc.matcher.match = lambda *args: Match("outside_local_fit")
        for i in range(1, 9):
            loc.add_odom(Odom(i / 100, GENERATION, self.origin))
            loc.match_scan(ray_scan(course, i / 100), i / 100)
            expected = "odom_only" if i < 3 else "degraded" if i < 8 else "lost"
            self.assertEqual(loc.estimate(i / 100).status, expected)
        with self.assertRaises(ValueError):
            LossLimits(lost_m=.2)

    def test_settle_requires_continuous_measured_pose_and_twist(self):
        check = Arrival(ArrivalLimits(stationary_s=.1))

        def update(ms, x=0., yaw=math.tau, speed=0., spin=0.):
            return check.update(ms * 10**6, (complex(x), yaw), (speed, spin), (0j, 0.))

        for ms, bad in enumerate((dict(x=.1), dict(yaw=.1), dict(speed=.1), dict(spin=.1))):
            self.assertFalse(update(ms * 100))
            self.assertFalse(update(ms * 100 + 50, **bad))
        self.assertFalse(update(400))
        self.assertFalse(update(510))
        self.assertFalse(update(560))
        self.assertTrue(update(610))


class LocalizationTest(unittest.TestCase):
    def test_second_frame_after_gap_uses_body_speed_for_translation(self):
        loc, _ = fixture()
        def frame(t, x, speed):
            return Odom(t, GENERATION, Pose(x, 0., 0.), (speed, 0., 0.))
        loc.initialize(frame(0., 0., 4.), Pose(0., 0., 0.))
        loc.add_odom(frame(.02, .02, 4.))
        self.assertAlmostEqual(loc.estimate(.03, predict_to_now=True).map_T_base.x, .03)
        loc.add_odom(frame(.09, .09, 4.))
        loc.add_odom(frame(.11, .11, 4.))
        self.assertAlmostEqual(loc.estimate(.12, predict_to_now=True).map_T_base.x, .15)
        loc.add_odom(frame(.13, .13, 4.))
        self.assertAlmostEqual(loc.estimate(.14, predict_to_now=True).map_T_base.x, .14)

    def test_query_prediction_and_generation_boundary(self):
        loc, _ = fixture()
        def sample(i):
            t = i*.01
            return Odom(t, GENERATION, Pose(2*t*t, 0., math.remainder(3.13+t, math.tau)))
        loc.initialize(sample(0), sample(0).pose)
        for i in range(1,5):
            loc.add_odom(sample(i))
        predicted = loc.estimate(.10, predict_to_now=True)
        self.assertAlmostEqual(predicted.map_T_base.x, .020)
        self.assertAlmostEqual(math.remainder(predicted.map_T_base.yaw-3.23, math.tau), 0.)
        self.assertEqual(predicted.stamp, .10)
        self.assertEqual(loc.estimate(.10).stamp, .04)
        self.assertEqual(loc.estimate(.15, predict_to_now=True).status, 'odom_unavailable')
        loc.add_odom(Odom(.11, (2,0,5), Pose(0,0,0)))
        self.assertEqual(loc.estimate(.12, predict_to_now=True).status, 'needs_initialization')

    def test_query_prediction_from_50hz_capture_times(self):
        for stamps in ((.02, .04), (.02, .05), (.03, .05), (.03, .06), (.02, .06)):
            with self.subTest(stamps=stamps):
                loc, _ = fixture()
                origin = Pose(0.,0.,0.)
                loc.initialize(Odom(0., GENERATION, origin), origin)
                for t in stamps:
                    loc.add_odom(Odom(t, GENERATION, Pose(3*t*t, -t*t, 0.)))
                projected = loc.estimate(.095, predict_to_now=True).map_T_base
                expected = .095**2
                t0, t1 = stamps
                if t1-t0 > .031:
                    expected = t1*t1 + (t0+t1)*(.095-t1)
                self.assertAlmostEqual(projected.x,3*expected)
                self.assertAlmostEqual(projected.y,-expected)

    def test_mixed_capture_intervals_during_acceleration(self):
        # Exercise a skipped 100 Hz tick on either side of the middle pose.
        for ticks in ((0, 1, 2, 4), (0, 2, 3, 4), (0, 2, 3, 4, 5)):
            with self.subTest(ticks=ticks):
                loc, _ = fixture()
                for tick in ticks:
                    t = tick * .01
                    sample = Odom(t, GENERATION, Pose(3*t*t, -t*t, 0.))
                    if tick == 0:
                        loc.initialize(sample, sample.pose)
                    else:
                        loc.add_odom(sample)
                now = t + .074
                predicted = loc.estimate(now, predict_to_now=True).map_T_base
                self.assertAlmostEqual(predicted.x, 3*now*now)
                self.assertAlmostEqual(predicted.y, -now*now)

    def test_gap_boundary_on_mapped_capture_clock(self):
        loc, _ = fixture()
        origin = Pose(0., 0., 0.)
        loc.initialize(Odom(100., GENERATION, origin), origin)
        loc.add_odom(Odom(100.03, GENERATION, origin))
        loc.add_odom(Odom(100.08, GENERATION, origin))
        self.assertEqual(len(loc.history), 3)
        loc.add_odom(Odom(100.130001, GENERATION, origin))
        self.assertEqual(len(loc.history), 1)
        self.assertIsNotNone(loc.estimate(100.230001).map_T_base)
        self.assertIsNone(loc.estimate(100.230002).map_T_base)

    def test_body_twist_after_capture_gap(self):
        loc, _ = fixture()
        origin = Pose(0., 0., 0.)
        loc.initialize(Odom(0., GENERATION, origin), origin)
        loc.add_odom(Odom(.07, GENERATION, Pose(1., 2., math.pi/2), (2., 1., 4.)))
        age = .03
        est = loc.estimate(.10, predict_to_now=True)
        a = 4*age
        self.assertEqual(est.stamp, .10)
        self.assertAlmostEqual(est.map_T_base.x, 1.-(2*(1-math.cos(a))+math.sin(a))/4)
        self.assertAlmostEqual(est.map_T_base.y, 2.+(2*math.sin(a)-(1-math.cos(a)))/4)
        self.assertAlmostEqual(est.map_T_base.yaw, math.pi/2+a)
        self.assertEqual(loc.estimate(.10).stamp, .07)
        self.assertEqual(loc.estimate(.18, predict_to_now=True).status, "odom_unavailable")

    def test_deskew_equivalent_wrapped_and_continuous_headings(self):
        # Capture the actual points handed to the matcher, including a first
        # beam halfway between the two odometry timestamps crossing pi.
        class Recorder:
            def match(self, points, prediction, mount):
                self.points, self.prediction = points, prediction
                return Match("recorded")
        def replay(wrapped):
            matcher = Recorder()
            localizer = Localizer(matcher, Pose(.275, 0., 0.))
            for i in range(4):
                stamp = i*.01
                yaw = math.radians(179.7)+stamp*.5
                sample = Odom(stamp, GENERATION, Pose(4.273*stamp, 0.,
                              math.remainder(yaw, math.tau) if wrapped else yaw))
                if i == 0:
                    localizer.initialize(sample, sample.pose)
                else:
                    localizer.add_odom(sample)
                if i == 2:
                    estimate = localizer.estimate(.025, predict_to_now=True)
                    expected = math.radians(179.7)+.025*.5
                    self.assertAlmostEqual(math.remainder(estimate.map_T_base.yaw-expected,
                                                          math.tau), 0.)
            scan = Scan(.015, -.4, .1, .0015, .1, 2., np.ones(9))
            self.assertEqual(localizer.match_scan(scan, .03).reason, "recorded")
            return matcher
        baseline, wrapped = replay(False), replay(True)
        np.testing.assert_allclose(wrapped.points, baseline.points, atol=1e-10)
        self.assertAlmostEqual(math.remainder(wrapped.prediction.yaw-baseline.prediction.yaw,
                                              math.tau), 0.)

    # These large offsets test the matcher search window beyond the EKF prior.
    def test_delayed_scan_deskew_and_latest_odom_propagation(self):
        localizer, course = fixture(filter="fixed_gain")

        def trajectory(t):
            return 2.6 * t, .3 * t, 105. * t

        def local_pose(t):
            x, y, yaw_deg = trajectory(t)
            return Odom(t, GENERATION, Pose(x, y, math.radians(yaw_deg)))

        localizer.initialize(local_pose(0.), Pose(.08, -.07, .06))
        for tick in range(1, 12):
            localizer.add_odom(local_pose(tick / 100))
        scan = ray_scan(course, .04, .00025, trajectory)
        self.assertEqual(localizer.match_scan(scan, .14).reason, "awaiting_odom")
        for tick in range(12, 20):
            localizer.add_odom(local_pose(tick / 100))
        result = localizer.match_scan(scan, .19)
        self.assertEqual(result.reason, "accepted")
        self.assertLess(result.rms_m, .006)
        self.assertLess(math.hypot(result.correction.x + .08, result.correction.y - .07), .015)
        state = localizer.estimate(.19)
        self.assertEqual(state.status, "localized")
        self.assertEqual(state.odom_T_base, local_pose(.19).pose)
        self.assertEqual(state.last_match_stamp, .04)
        self.assertEqual(localizer.match_scan(scan, .19).reason, "old_scan")

    def test_unknown_behind_shell_has_signed_distance_but_is_not_free(self):
        col = np.indices((40, 80))[1]
        matcher = GridMatcher(col == 40, col < 40, (0., 0.), .005)
        points = np.array([[x, .1] for x in (.19, .20, .2125, .27, .41)])
        distances, gradients = matcher.distances(points)
        np.testing.assert_allclose(distances, [.01, 0., -.0125, .30, .30], atol=1e-12)
        np.testing.assert_allclose(gradients, [[-1., 0.]] * 3 + [[0., 0.]] * 2)
        self.assertFalse(matcher.is_free(points[2]))

    def test_offset_seed_retains_end_wall(self):
        loc, course = fixture(filter="fixed_gain")
        scan = ray_scan(course)
        # Evaluate the raw match before any filter gain or innovation gate.
        for axis in range(2):
            for mm in (-150, -100, -50, 50, 100, 150):
                for deg in (-5, -3, -1, 0, 1, 3, 5):
                    with self.subTest(axis=axis, mm=mm, deg=deg):
                        seed = Pose(mm/1000 if axis == 0 else 0.,
                                    mm/1000 if axis == 1 else 0., math.radians(deg))
                        loc.initialize(Odom(0., GENERATION, Pose(0., 0., 0.)), seed)
                        result = loc.match_scan(scan, 0.)
                        self.assertEqual(result.reason, "accepted")
                        d = result.correction
                        self.assertLess(math.hypot(seed.x+d.x, seed.y+d.y), .020)
                        self.assertLess(abs(seed.yaw+d.yaw), math.radians(.1))

    def test_foreground_does_not_hide_wall_or_supply_missing_support(self):
        row = np.indices((240, 240))[0]
        matcher = GridMatcher(row == 200, row < 200, (-1., -1.), .01)
        wall = np.column_stack((np.linspace(-.8, .8, 60), np.ones(60)))
        foreground = np.column_stack((np.linspace(-.15, .15, 180), np.full(180, .2)))
        pose = Pose(0., .02, 0.)
        mount = Pose(0., 0., 0.)
        result = matcher.match(np.vstack((wall, foreground)), pose, mount)
        self.assertEqual(result.reason, "accepted_partial")
        self.assertEqual(result.inliers, 60)
        self.assertAlmostEqual(result.correction.y, -.02, places=5)
        sparse = np.vstack((wall[:23], foreground))
        self.assertEqual(matcher.match(sparse, pose, mount).reason, "low_overlap")
        # Off-map points still count against the 60% requirement.
        outside = foreground + (3., 0.)
        self.assertEqual(matcher.match(np.vstack((wall, outside)), pose, mount).reason,
                         "low_overlap")

    def test_thin_corner_matches_the_two_faces_visible_to_the_scanner(self):
        occupied = np.zeros((240, 240), dtype=bool)
        occupied[160:164, :] = True
        occupied[:, 160:164] = True
        matcher = GridMatcher(occupied, ~occupied, (-1., -1.), .01)
        along = np.linspace(0., .57, 50)
        face = np.full_like(along, .60)
        points = np.vstack((np.column_stack((face, along)), np.column_stack((along, face))))
        # A 4 cm seed error places both sets of returns exactly on the back faces.
        match = matcher.match(points, Pose(.04, .04, 0.), Pose(0., 0., 0.))
        self.assertEqual(match.reason, "accepted")
        self.assertAlmostEqual(match.correction.x, -.04, delta=.002)
        self.assertAlmostEqual(match.correction.y, -.04, delta=.002)
        self.assertAlmostEqual(match.correction.yaw, 0., delta=.002)

    def test_parallel_walls_do_not_measure_along_wall_displacement(self):
        localizer, course = fixture(corridor=True, filter="fixed_gain")
        localizer.initialize(Odom(0., GENERATION, Pose(0., 0., 0.)), Pose(.08, -.05, .025))
        result = localizer.match_scan(ray_scan(course), .03)
        self.assertEqual(result.reason, "accepted_partial")
        self.assertAlmostEqual(result.correction.x, 0., places=8)
        self.assertAlmostEqual(result.correction.y, .05, delta=.004)
        self.assertAlmostEqual(result.correction.yaw, -.025, delta=.004)
        self.assertEqual(localizer.estimate(.03).status, "partially_localized")

    def test_inverted_front_half_scan_preserves_observable_corrections(self):
        angles = -np.radians(np.arange(-90, 91))
        for corridor in (True, False):
            with self.subTest(corridor=corridor):
                estimator, course = fixture(corridor=corridor, filter="fixed_gain")
                estimator.initialize(Odom(0., GENERATION, Pose(0., 0., 0.)), Pose(.08, -.05, .025))
                # Upright scan returned in reverse acquisition order after the forward-axis flip.
                ranges = course.scan((0., 0., 0.), angles[::-1])[::-1]
                scan = Scan(0., angles[0], angles[1] - angles[0], 0., .1, 6., ranges)
                match = estimator.match_scan(scan, 0.)
                self.assertEqual(match.reason, "accepted_partial" if corridor else "accepted")
                self.assertAlmostEqual(match.correction.y, .05, delta=.01)
                self.assertAlmostEqual(match.correction.yaw, -.025, delta=.01)
                if corridor:
                    self.assertAlmostEqual(match.correction.x, 0., places=8)

    def test_repeated_single_wall_point_cannot_constrain_heading(self):
        localizer, course = fixture(corridor=True)
        origin = Pose(0., 0., 0.)
        row, _ = np.argwhere(course.occupied)[0]
        wall_y = course.origin[1] + (row + 1) * course.resolution
        points = np.tile((.4, wall_y), (50, 1))
        result = localizer.matcher.match(points, origin, localizer.mount)
        self.assertEqual(result.reason, "weak_geometry")
        self.assertIsNone(result.correction)

    def test_rejects_outliers_expires_and_requires_new_seed_after_restart(self):
        localizer, course = fixture()
        pose = Pose(0., 0., 0.)
        localizer.initialize(Odom(0., GENERATION, pose), pose)
        self.assertEqual(localizer.match_scan(ray_scan(course), .04).reason, "accepted")
        for tick in range(1, 46):
            localizer.add_odom(Odom(tick / 100, GENERATION, pose))
        self.assertEqual(localizer.estimate(.45).status, "degraded")
        self.assertEqual(localizer.match_scan(ray_scan(course), .45).reason, "stale_scan")
        bad = Scan(.45, -2.35, .01, 0., .1, 6., np.full(471, .18))
        self.assertEqual(localizer.match_scan(bad, .45).reason, "low_overlap")
        self.assertEqual(localizer.estimate(.56).status, "odom_unavailable")
        localizer.add_odom(Odom(.46, GENERATION, None))
        localizer.add_odom(Odom(.47, GENERATION, pose))
        self.assertEqual(localizer.estimate(.47).status, "lost")
        self.assertEqual(localizer.match_scan(ray_scan(course, .455), .47).reason, "no_odom_at_scan")
        restarted = Odom(.48, (2, 0, 5), pose)
        self.assertFalse(localizer.add_odom(restarted))
        self.assertFalse(localizer.add_odom(Odom(.49, GENERATION, pose)))
        self.assertEqual(localizer.estimate(.49).status, "needs_initialization")
        localizer.initialize(restarted, pose)
        self.assertEqual(localizer.estimate(.49).status, "odom_only")

    def test_f405_can_codec_and_scan_adapter(self):
        decoder = Decoder()
        for seq, validity in [(1, 7), (2, 6), (3, 63)]:
            header = struct.pack("<BBHQIQII", 2, 1, 32, 7, seq, 150000 + seq * 2000, 2, 5)
            block = header + struct.pack("<iiiiiiII", 1543, -873, 181000, 1000, -500, 90000, 7, validity)
            block += struct.pack("<I", zlib.crc32(block))
            for index, offset in enumerate(range(0, len(block), 5)):
                frame = struct.pack("<HB", seq, index) + block[offset:offset + 5].ljust(5, b"\0")
                record = decoder.feed(0x304, frame, 10. + .01 * seq + index * .00005)
            sample = f405_pose(record, capture_s=8. + seq * .002)
            self.assertEqual(sample.generation, (7, 2, 5))
            self.assertEqual(sample.stamp, 8. + seq * .002)
            if seq == 3:
                np.testing.assert_allclose(sample.body_twist, (1., -.5, math.pi/2))
            else:
                self.assertIsNone(sample.body_twist)
            if seq != 2:
                self.assertAlmostEqual(sample.pose.x, .1543)
                self.assertAlmostEqual(sample.pose.y, -.0873)
                self.assertAlmostEqual(sample.pose.yaw, math.radians(181))
            else:
                self.assertIsNone(sample.pose)
        with self.assertRaises(ValueError):
            f405_pose(record, capture_s=None)

        message = SimpleNamespace(header=SimpleNamespace(frame_id="laser"), angle_min=-.1,
                                  angle_increment=.1, time_increment=.01, range_min=.1,
                                  range_max=6., ranges=[1., float("inf"), 2.])
        scan = laser_scan(message, frame_id="laser", capture_s=8.)
        self.assertAlmostEqual(scan.end, 8.02)
        with self.assertRaises(ValueError):
            laser_scan(message, frame_id="other", capture_s=8.)


if __name__ == "__main__":
    unittest.main()
