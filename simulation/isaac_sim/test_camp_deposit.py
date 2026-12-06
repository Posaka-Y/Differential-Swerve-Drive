"""Check the release interlocks and observation-based strategy accounting."""
import unittest

from camp_deposit import CampDeposit, Observation, Phase


class TestCampDeposit(unittest.TestCase):
    def setUp(self):
        self.seq = CampDeposit("Red")
        self.now = 0.
        obs = Observation(0., True, True, "Red10")
        self.assertFalse(self.seq.begin("Blue10", obs))
        self.assertTrue(self.seq.begin("Red10", obs))

    def step(self, **changes):
        self.now += .025
        state = dict(time=self.now, permitted=True, base_stopped=True, held="Red10",
                     at_target=True, arm_stopped=True, over_opening=True)
        return self.seq.tick(Observation(**(state | changes)))

    def positioned(self):
        for _ in range(3):
            self.assertFalse(self.step())
        self.assertEqual(self.seq.phase, Phase.RELEASE)

    def test_one_shot_and_confirmation(self):
        self.positioned()
        self.assertEqual(sum(self.step() for _ in range(6)), 1)
        for identity in (None,"Red11"):
            for _ in range(12):
                self.step(held=None,contained_ball=identity,ball_stopped=True)
            self.assertFalse(self.seq.stored)
        for _ in range(5):
            self.step(held=None,contained_ball="Red10",ball_stopped=True)
        self.step(held=None)  # lost sight resets the dwell
        for _ in range(9):
            self.step(held=None,contained_ball="Red10",ball_stopped=True)
        self.assertFalse(self.seq.stored)
        for _ in range(5):
            self.step(held=None,contained_ball="Red10",ball_stopped=True)
        self.assertEqual(self.seq.stored, {"Red10"})
        self.assertEqual(self.seq.phase, Phase.DONE)
        self.assertFalse(self.seq.begin("Red10", Observation(self.now,True,True,"Red10")))

    def test_pose_lost_at_release(self):
        self.positioned()
        self.assertFalse(self.step(over_opening=False))
        self.assertEqual(self.seq.phase,Phase.FAULT)
        self.assertFalse(self.step())
        self.assertFalse(self.seq.stored)

    def test_lost_supply(self):
        self.step(held=None)
        self.assertEqual(self.seq.phase,Phase.FAULT)

    def test_no_restart_after_disconnect(self):
        self.now += .2
        self.assertFalse(self.step())
        self.assertFalse(self.seq.begin("Red10",Observation(self.now,True,True,"Red10")))
        self.assertEqual(self.seq.phase,Phase.FAULT)

    def test_explicit_recovery_does_not_resume_motion(self):
        self.positioned()
        for _ in range(6):
            self.step()
        self.step(permitted=False,held=None)
        inspected = Observation(self.now+.1,True,True,None,arm_stopped=True)
        self.assertFalse(self.seq.recover(inspected,{"Blue10"}))
        self.assertTrue(self.seq.recover(inspected,{"Red10"}))
        self.assertEqual(self.seq.phase,Phase.IDLE)
        self.assertFalse(self.seq.tick(inspected))
        self.assertFalse(self.seq.begin("Red10",inspected))
        self.assertEqual(self.seq.stored,{"Red10"})

    def test_moving_base(self):
        self.positioned()
        self.assertFalse(self.step(base_stopped=False))
        self.assertEqual(self.seq.phase,Phase.FAULT)

    def test_detachment_failure(self):
        self.positioned()
        for _ in range(180):
            self.step(held="Red10",contained_ball="Red10",ball_stopped=True)
        self.assertEqual(self.seq.phase,Phase.FAULT)
        self.assertFalse(self.seq.stored)


if __name__ == "__main__":
    unittest.main()
