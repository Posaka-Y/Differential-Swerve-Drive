"""Generate separate, identity-checked ROS overlays for A/C triplets. No launch."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from tools.fullrate import rpm_trials
from tools.fullrate.build_reversal import BASE, BIN, change, digest

HERE = Path(__file__).resolve().parent


def build(root, candidate, out, guard_a=None):
    if out.exists():
        raise FileExistsError(out)
    info = json.loads((candidate / "candidate.json").read_text())
    binary = candidate / "firmware/build/canonical-can" / BIN
    tag = int(info["tag"], 16)
    baseline = 0xD7B726BD
    if bool(info.get("rpm_guard")) != (guard_a is not None):
        raise ValueError("A and C must use the same RPM guard")
    if guard_a is not None:
        a = json.loads((guard_a / "guard.json").read_text())
        ab = guard_a / "firmware/build/canonical-can" / BIN
        baseline = int(a["tag"], 16)
        if (
            a["base"] != "d7b726bd"
            or baseline != 0x88922300
            or digest(ab) != a["sha256"]
            or a["sha256"]
            != "f5d90939b7090c05cf6634f54f95a6313404252d5d602eb20f287a916591a17c"
            or int(ab.with_suffix(".build_id").read_text()[:8], 16) != baseline
            or digest(guard_a / "firmware/include/control/c620_rpm_guard.h")
            != digest(candidate / "firmware/include/control/c620_rpm_guard.h")
        ):
            raise ValueError("guarded baseline mismatch")
    if (
        not tag
        or tag in (baseline, 0xD7B726BD)
        or digest(binary) != info["candidate_sha256"]
        or digest(BASE / "artifacts" / BIN) != info["base_sha256"]
        or int(binary.with_suffix(".build_id").read_text()[:8], 16) != tag
    ):
        raise ValueError("candidate mismatch")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        temp = Path(tmp)
        rpm_trials.build(root, temp / "single")
        for variant, expected in [("A", baseline), ("C", tag)]:
            dest = temp / "trials" / variant
            shutil.copytree(temp / "single/rpm30", dest)
            pkg = dest / "dsd_ros2"
            shutil.copyfile(HERE / "repeat_plan.py", pkg / "repeat_plan.py")
            runner = pkg / "roundtrip_node.py"
            change(
                runner,
                "from .rpm_profile import SPEED, Plan, TRIAL_RPM",
                f'''from .rpm_profile import SPEED, Plan as SinglePlan, TRIAL_RPM, relative
from .repeat_plan import check_identity, repeated_plan, COUNT
Plan = repeated_plan(SinglePlan, relative)
EXPECTED_DRIVE = {expected}
VARIANT = "{variant}"''',
            )
            change(
                runner,
                "        self.start_boot = None",
                """        self.start_boot = None
        self.trial_boots = None
        self.peer_stamp = -math.inf""",
            )
            change(
                runner,
                "            if p.type == STATUS:",
                """            if p.type == link.PEER_DIAG and not p.flags and len(p.payload)==link.LAYOUT[link.PEER_DIAG].size:
                self.peer_stamp = now
            if p.type == STATUS:""",
            )
            change(
                runner,
                "            if ms > 180000:",
                """            if now - self.peer_stamp >= 0.5:
                faults.append("peer identity stale")
            if not faults:
                self.trial_boots = check_identity(s, EXPECTED_DRIVE, self.trial_boots)
            if ms > 180000:""",
            )
            change(
                runner,
                "{TRIAL_RPM} rpm上限・中立でOptionsを1回",
                "{VARIANT} {TRIAL_RPM} rpm・自動3往復・中立でOptionsを1回",
            )
            change(
                runner,
                "中立でR1保持。3秒静止後に前進、折返しで3秒静止後に自動後退",
                "中立でR1保持。0.8 m自動3往復、折返し・帰着で各3秒静止後に再発進。終了まで離れる",
            )
            change(
                runner,
                "self.transition(self.cycle.phase)",
                """self.transition(self.cycle.phase)
                if getattr(self,"shown_round",0)!=self.cycle.index:
                    self.shown_round=self.cycle.index
                    self.get_logger().info(f"往復 {self.shown_round}/{COUNT}")""",
            )
            change(
                runner,
                '"trial_rpm_limit": TRIAL_RPM,',
                """"trial_rpm_limit": TRIAL_RPM,
                            "variant": VARIANT, "drive_tag": EXPECTED_DRIVE,
                            "peer_boots": self.trial_boots,
                            "round_index": self.cycle.index if self.cycle else 0,
                            "rounds": self.cycle.rounds if self.cycle else [],""",
            )
            recorder = pkg / "trial_recorder_node.py"
            change(
                recorder,
                '"windows": row["windows"],',
                """"windows": row["windows"],
            "rounds": row["rounds"], "round_index": row["round_index"],
            "variant": row["variant"], "drive_tag": row["drive_tag"],
            "peer_boots": row["peer_boots"], "trial_rpm_limit": row["trial_rpm_limit"],""",
            )
            change(
                recorder,
                "            self.get_logger().info(json.dumps(score(self.folder)))",
                """            self.get_logger().info(json.dumps(score(self.folder)))
            from tools.vision.cross_score import windows
            scores = []
            for part in result["rounds"]:
                w = part["windows"]
                scores.append(dict(index=part["index"],
                    relative=windows(self.folder,w["start"],w["home"]),
                    cumulative=windows(self.folder,result["windows"]["start"],w["home"])))
            (self.folder/"round_scores.json").write_text(json.dumps(scores,allow_nan=False))""",
            )
            for p in pkg.glob("*.py"):
                compile(p.read_text(), str(p), "exec")
            plan = dest / "plan.json"
            meta = json.loads(plan.read_text())
            meta["single_ideal_s"] = meta.pop("ideal_cycle_s")
            meta.update(
                variant=variant,
                expected_drive=f"{expected:08x}",
                rounds=3,
                rpm_guard=bool(info.get("rpm_guard")),
                sha256={p.name: digest(p) for p in sorted(pkg.glob("*.py"))},
            )
            plan.write_text(json.dumps(meta, indent=2) + "\n")
        (temp / "trials").rename(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "candidate", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--guard-a", type=Path)
    args = ap.parse_args()
    build(args.root, args.candidate, args.out, args.guard_a)
