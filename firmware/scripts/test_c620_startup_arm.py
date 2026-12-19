"""Five packaged ARM images. Delay each virtual C620 pair after coil ON."""
import argparse
from pathlib import Path

from test_rotation_arm import BUILD, Rig, images, link, stage, trial


class Startup(Rig):
    def __init__(self, build=BUILD, relay=images.CENTRAL_R11):
        super().__init__(build, relay)
        self.transitions = []
        self.advance(900)

    def configure(self, delay):
        self.motor_delays = (delay, max(0, delay-60), max(0, delay-20))
        self.transitions.clear()
        self.off = None
        self.start = None

    def route(self, ident, data):
        if 0x411 <= ident <= 0x413:
            assert not self.central.coil
            if self.start is None:
                self.start = self.ms
        if ident == 0x21 or 0x231 <= ident <= 0x233:
            assert self.ms - self.coil_at >= max(self.motor_delays)
        super().route(ident, data)

    def publish(self, packet):
        super().publish(packet)
        if packet.type == link.STATE_FAST:
            state = self.state[7:10]
            if not self.transitions or state != self.transitions[-1][1]:
                self.transitions.append((self.ms, state))

    def spin_once(self, timeout_sec=0):
        powered = self.central.coil
        super().spin_once(timeout_sec)
        if powered and not self.central.coil:
            self.off = self.ms

    def check(self, mode, delay):
        assert self.start is not None and not self.central.coil
        trace = [(t-self.start, s) for t, s in self.transitions if t >= self.start]
        print(mode, self.motor_delays, "ms from PREPARE", trace, flush=True)
        assert any(s == (1, 0, 1) for t, s in trace)
        if delay > 2000:
            # The 10 ms STATE_FAST stream can skip the timeout reason
            # when the aborted rotation requests STOP on the next 5 ms tick.
            assert self.off-self.start == 2000
            assert any(2000 <= t < 2010 and s[0] == s[2] == 0 for t, s in trace)
            assert not self.grants and not self.cmd_count and self.state[7] == 0
        else:
            assert any(delay <= t < 2000 and s == (2, 0, 1) for t, s in trace)
            assert not any(s[0] == 5 for t, s in trace)
            assert self.state[7] == 0

    def run_motion(self, action, delay):
        self.configure(delay)
        self.ordinary = True
        for d in self.drives:
            d.angle = 0
        self.advance(60)
        idle = link.CONNECTED | link.NEUTRAL

        def pad(flags, vx=0):
            self.sample += 1
            self.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(
                self.sample, 0, flags, vx, 0, 0))

        pad(idle)
        self.advance(20)
        pad(idle | link.OPTIONS)
        self.send_mode(link.ARM)
        for _ in range(108):
            self.advance(20)
            if self.state[7] == 2:
                break
            pad(idle)
        assert self.epoch == 1
        if delay <= 2000:
            assert self.state[7] == 2 and self.grants == 3
            pad(idle | link.R1)
            if action == link.RUN_TRAJ:
                self.send(link.TRAJECTORY_CHUNK, link.trajectory_chunk(
                    1, self.epoch, self.central_us(self.monotonic_ns()) + 2000,
                    [(60000, 0., .01) + (0.,)*9]))
                self.advance(10)
            self.send_mode(action)
            if action == link.RUN_TELEOP:
                self.advance(10)
                pad(link.CONNECTED | link.R1, .01)
            self.advance(20)
            assert self.cmd_count and self.turns
            assert self.state[7] == 3 and self.state[-1] == int(action == link.RUN_TRAJ), self.state
            self.send_mode(link.STOP)
            self.advance(300)
        self.check("teleop" if action == link.RUN_TELEOP else "trajectory", delay)


def rotation(rig, mode, delay):
    rig.configure(delay)
    try:
        stage(rig, mode)
    except RuntimeError:
        if delay <= 2000 or rig.phases[-1] != trial.ABORT:
            raise
    else:
        assert delay <= 2000 and rig.phases[-1] == trial.DONE
    if mode == "turn-power":
        assert not rig.cmd_count and not rig.grants
        assert all(not any(a or b for a, b in d.currents) for d in rig.drives)
    elif delay <= 2000:
        assert rig.grants == 3 and rig.turns and rig.epoch == 2
    rig.check(mode, delay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r10-build", type=Path, required=True)
    r = Startup(parser.parse_args().r10_build, images.CENTRAL_R10)
    r.configure(1750)
    try:
        stage(r, "turn-power")
    except RuntimeError as exc:
        print("r10", exc, r.transitions, flush=True)
        assert "故障停止・動力OFF確認済み（理由コード 4）" in str(exc)
        assert str(exc.__cause__) in str(exc)
        assert r.phases == [1, 2, 3, 8] and r.state[7:10] == (5, 4, 0)
        assert not (r.grants or r.cmd_count or r.central.coil)
    else:
        raise AssertionError("r10 did not reproduce DriveLost")
    for delay in (0, 500, 1000, 1750, 1900, 2100):
        r = Startup()
        rotation(r, "turn-power", delay)
        if delay > 2000:
            r = Startup()
            rotation(r, "turn-power", 0)  # Independent qualification for lift.
        rotation(r, "turn-lift", delay)
        for action in (link.RUN_TELEOP, link.RUN_TRAJ):
            Startup().run_motion(action, delay)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main()
