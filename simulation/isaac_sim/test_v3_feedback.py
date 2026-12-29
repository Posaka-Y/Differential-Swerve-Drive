"""Coordinate and saved-lane regressions without a running simulator."""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_field_lab import V3
from v3_overnight import DEFAULT, grid


def test_observe_body_twist():
    host = V3.__new__(V3)
    host.spec = dict(max_travel_m=1, max_yaw_deg=180)
    host.status = dict(reason="idle")
    host.cap = 600
    host.pose = (0., 0., 0.)
    with patch("v3_field_lab.f405_pose", side_effect=lambda p: p):
        for tick, x, y, yaw in [(0, 0, 0, 30), (10, 0, 0, 120), (20, -5, 5*3**.5, 120)]:
            host.observe(tick, SimpleNamespace(x_mm=x, y_mm=y, yaw_deg=yaw), 0, False)
    assert host.twist == pytest.approx((1, 0, 0))


def test_overnight_grid_default():
    assert grid()["v3_default"] == DEFAULT
    assert DEFAULT["kp_xy"] == 4.5 and DEFAULT["feedback_taper_mps"] == .05


def test_archived_lane():
    from unittest.mock import Mock
    lib = Mock()
    lane = dict(setting="v3_default", params={"delay_ms": 0},
                tune=dict(kp_xy=7., kp_yaw=6., max_corr_v=.4, max_corr_omega=1., drive_accel_ff_gain=2.))
    with patch("v3_field_lab.plan_from_dict") as plan, patch("v3_field_lab.parse_config"):
        plan.return_value.constraints.wheel_max_rpm = 600
        V3(Mock(), lib, lane, {"trajectory": {"follower": {}}})
    assert lib.v3_sim_create.call_args.args[1:] == (7., 6., .4, 1., .15, .08, .2, 2., 600)
