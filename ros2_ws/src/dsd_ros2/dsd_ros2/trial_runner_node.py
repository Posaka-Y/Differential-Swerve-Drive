"""Trial orchestration, hold windows and quality reporting."""
import cmath
import json

from std_msgs.msg import ByteMultiArray, String, UInt8MultiArray
from tools.link import dsd_link as link

from . import octets, qos, run
from .session_node import STATE_JITTER_US, SessionNode
from .trajectory import TRENCH_ROUTES, chunk
from .multi_trial import MultiTrial
from .trial_scenarios import load_scenario


class TrialRunner(SessionNode):
    def __init__(self, **kwargs):
        super().__init__("dsd_trial", **kwargs)
        self.trial_config = self.declare_parameter("trial_config", "").value
        self.multi = self.declare_parameter("multi_preset", "").value
        self.require_peers = self.declare_parameter("require_peers", True).value
        route = self.declare_parameter("route", "").value
        if route:
            if route not in TRENCH_ROUTES or self.multi or self.trial_config:
                raise ValueError("expected a single trench trial")
            self.trial_config = dict(scenario=route, team=self.declare_parameter("team", "blue").value,
                                     speed_m_s=self.declare_parameter("trench_speed", 0.5).value)
        self.plan = MultiTrial(self.multi) if self.multi else load_scenario(self.trial_config)
        self.ground = self.declare_parameter("ground_trial", False).value
        self.configure_session(self.ground, self.multi, self.require_peers)
        self.chunks = self.create_publisher(ByteMultiArray, "/cmd/trajectory_chunk", qos.QOS_CMD_STREAM)
        self.status = self.create_publisher(String, "/trial/status", qos.QOS_EVENT)
        self.sent = False
        self.seq = self.deviations = 0
        self.metrics = {}

    def report(self, phase, reason=None):
        result = dict(scenario=self.plan.name, trial_config=self.trial_config,
                      tolerance_m=self.plan.tolerance, tolerance_rad=self.plan.angle_tol,
                      safety_m=self.plan.limit, safety_rad=self.plan.angle_limit,
                      session=self.session, phase=phase, reason=reason,
                      deviations=self.deviations, seq=self.seq, **self.metrics)
        if self.probe:
            result.update(polarity_phase=self.probe.phase, polarity_mask=self.probe.mask,
                          polarity_reused=self.probe.reused)
        result["safety_fault"] = reason is not None and reason != "operator stop"
        result["quality_pass"] = self.deviations == 0
        if self.multi and self.done:
            result.update(windows=self.plan.windows, events=self.plan.events)
            if not self.plan.done and self.plan.hold:
                result["events"] = self.plan.events + self.plan.hold.events
        self.status.publish(String(data=json.dumps(result, allow_nan=False)))

    def execute(self, msg):
        now, epoch, state, *_ = msg.data
        if not self.seq:
            trench = not self.multi and self.plan.name in TRENCH_ROUTES
            self.origin, self.heading = self.survey if trench else self.pose
        if now + STATE_JITTER_US < self.next:
            return
        if self.multi and now-self.next >= 80_000:
            return self.finish("multi-trial update gap")
        self.next = now + 20_000
        if state == 2 and now > self.start + 50_000:
            return self.finish("RUN timeout")
        t = (now-self.start)*1e-6
        p, yaw = self.pose
        local = (p-self.origin)*cmath.exp(-1j*self.heading)
        try:
            if self.multi:
                self.metrics = self.plan.observe(t, local, yaw-self.heading, self.twist, self.wheels)
            else:
                self.metrics = self.plan.evaluate(t, local, yaw-self.heading)
        except (ValueError, RuntimeError) as error:
            return self.finish(str(error))
        self.metrics["elapsed_s"] = t
        self.deviations += int(not self.metrics["quality_ok"])
        if self.metrics["safety_fault"]:
            return self.finish("tracking safety limit")
        complete = self.plan.done if self.multi else t >= self.plan.duration
        if complete:
            return self.finish()
        self.seq += 1
        data = chunk(self.plan, self.seq, epoch, now+40_000, self.start, self.origin, self.heading)
        self.chunks.publish(octets(data))
        if not self.sent and now >= self.start-20_000:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TRAJ]))
            self.sent = True
        self.report("running" if state == 3 else "priming")


def main():
    run(TrialRunner)
