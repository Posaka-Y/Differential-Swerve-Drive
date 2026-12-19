"""Prove base stage OFF handoff over the real ROS executor with no devices."""

import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from test_rotation_handoff_ros import IdleUpper, NeutralPad, Replay, recording

from tools import low_speed, ob_demo
from tools.link import dsd_link as link
from tools.rotation_trial import trial_baseline


def test_handoff():
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        serial = Replay(recording(9))
        stack.callback(serial.close)
        upper, pad = IdleUpper(), NeutralPad()
        stack.enter_context(patch.dict(sys.modules, serial=SimpleNamespace(Serial=lambda *a, **kw: serial)))
        stack.enter_context(patch.object(ob_demo, "paths", return_value=(folder, folder)))
        stack.enter_context(patch("tools.dsd.report.tty_path", return_value=True))
        stack.enter_context(patch.object(ob_demo, "find_dualsense", return_value=pad))
        stack.enter_context(patch("tools.upper_dm.link.load_uid", return_value=bytes(12)))
        adapter = stack.enter_context(patch("tools.upper_dm.transport.J301"))
        stack.enter_context(patch("tools.upper_dm.client.UpperClient", return_value=upper))
        node = stack.enter_context(patch("dsd_ros2.upper_dm_node.UpperDm"))
        stack.enter_context(patch.object(low_speed, "listen", return_value=MagicMock()))

        def handoff(args, bridge, monitor, executor, log, out, gamepad, inspection, trial):
            assert gamepad is pad and bridge.ob_mode == "low_speed" and not bridge.ob_ready
            trial_baseline(monitor.store.snapshot(), inspection)
            assert all(
                not sub.topic_name.endswith(("/teleop_input", "/mode_req", "/upper_goal"))
                for sub in bridge.subscriptions
            )
            bridge.send_mode(link.ARM)
            bridge.ob_ready = True
            try:
                bridge.send_mode(link.RUN_TRAJ)
                for kind in (
                    link.UPPER_GOAL,
                    link.ROTATION_SETUP,
                    link.TRAJECTORY_CHUNK,
                    link.CAN_MAINT,
                ):
                    bridge.send(kind, b"")
            finally:
                bridge.ob_ready = False
            return 0

        run = stack.enter_context(patch.object(low_speed, "run", side_effect=handoff))
        assert (
            ob_demo.main(
                [
                    "base-lift",
                    "--base-authorized",
                    "--can3",
                    "mock",
                    "--robot-root",
                    str(folder),
                    "--api-port",
                    "0",
                ]
            )
            == 0
        )
        run.assert_called_once()
        node.assert_not_called()
        adapter.assert_called_once_with(folder, bytes(12), control=False)
        assert not upper.calls and not upper.enabled and pad.closed
        assert set(serial.commands) == {link.HELLO, link.TIME_SYNC}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    test_handoff()
