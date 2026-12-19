"""固有名のオフライン ROS コピーを生成する。機体との通信なし。"""

import argparse
import json
import runpy
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from tools.fullrate import rpm_trials
from tools.fullrate.build_reversal import BIN, change, digest
from tools.fullrate.multi_plan import PRESETS, schedule
from tools.fullrate.repeat_host import HERE, overlay


def generate(root, dest, name, table):
    pkg = overlay(dest, "A", 0x88922300)
    shutil.copy(HERE / "multi_plan.py", pkg)
    profiles = []
    for i, c in enumerate(table):
        p = pkg / f"leg{i}.py"
        p.write_text(rpm_trials.profile_source(root, c.rpm))
        change(
            p,
            "DISTANCE = 0.8",
            f"from .multi_plan import observe\nDISTANCE = {c.distance}",
        )
        change(p, "REST = 3.0", f"REST = {c.rest}")
        change(p, "self.done = False", "self.done = False\n        self.holds = {}")
        change(
            p,
            """        if not still:
            if self.arrival is None or t - self.arrival > 1.5:
                raise RuntimeError("静止を確認できません")""",
            """        observe(self,t,pose,wheels,still,REST)
        if not still:""",
        )
        profiles.append(
            SimpleNamespace(**runpy.run_path(str(p), run_name="tools.fullrate.leg"))
        )
    meta = schedule(table, profiles)
    meta.update(preset=name, conditions=[c._asdict() for c in table], drive="88922300")
    (dest / "plan.json").write_text(json.dumps(meta, indent=2))
    count = len(meta["rows"])
    repeat = pkg / "repeat_plan.py"
    change(repeat, "COUNT = 3", f"COUNT = {count}")
    change(
        repeat,
        "                self.part = single()",
        "                self.part = self.profile.Plan()",
    )
    runner = pkg / "roundtrip_node.py"
    change(
        runner,
        "Plan = repeated_plan(SinglePlan, relative)",
        f'''from .multi_plan import factory, Pad
from . import {", ".join(f"leg{i}" for i in range(len(table)))}
ROWS = {meta["rows"]!r}
PRESET = "{name}"
Plan = factory(repeated_plan, [{", ".join(f"leg{i}" for i in range(len(table)))}], ROWS)
SPEED = leg0.SPEED''',
    )
    change(runner, "ms > 180000", f"ms > {meta['deadline_s'] * 1000}")
    change(
        runner,
        "{VARIANT} {TRIAL_RPM} rpm・自動3往復",
        "A {PRESET} 自動{COUNT}往復・R1操作不要",
    )
    change(
        runner,
        """                if r1:
                    raise RuntimeError("release R1 before start")
                if options and s.released:""",
        """                if options and s.released and not self.previous_options:""",
    )
    change(
        runner,
        "options, r1, circle, axes = reading",
        "options, pad_r1, circle, axes = reading",
    )
    change(
        runner,
        "        self.cycle = None",
        """        self.pad = Pad(self.pad)
        self.cycle = None""",
    )
    change(
        runner,
        "if options and s.released and not self.previous_options:",
        """if not self.pad.check(options):
                    s.released = False
                if options and s.released and not self.previous_options:
                    self.pad.started=True
                    start_edge=True""",
    )
    change(
        runner,
        "if circle or any(axes):",
        """if self.pressed:
                self.pad.check(options)
            if circle or any(axes):""",
    )
    change(runner, "v = 0.0", "v = 0.0\n        host_r1 = start_edge = False")
    change(
        runner,
        """                    self.transition("中立でR1保持。0.8 m自動3往復、折返し・帰着で各3秒静止後に再発進。終了まで離れる")
                    if not r1:
                        self.r1_up = True
                    elif self.r1_up:
                        self.cycle = Plan()""",
        """                    self.transition("極性確認済み・自動往復。終了まで離れる")
                    if self.r1_up:
                        self.cycle = Plan()
                    self.r1_up = True""",
    )
    change(
        runner,
        """                elif r1:
                    raise RuntimeError("R1 before polarity acknowledgement")""",
        """                else:
                    self.r1_up = False""",
    )
    change(
        runner,
        """                if not r1 or options or s.state[0] not in (2, 3):
                    raise RuntimeError("R1 released" if not r1 else "operator mode changed")""",
        """                if s.state[0] not in (2, 3):
                    raise RuntimeError("operator mode changed")""",
    )
    change(
        runner,
        """                frame = s.poll(ms, (options, r1, circle, (v / SPEED, 0.0, 0.0)))
            else:
                frame = s.poll(ms, reading)""",
        """                s.speed = self.cycle.profile.SPEED
                frame = s.poll(ms, (False, True, False, (v / s.speed, 0.0, 0.0)))
            else:
                frame = s.poll(ms, (start_edge, False, False, axes))""",
    )
    change(
        runner,
        "                self.send(p.type, p.payload)",
        """                if p.type == link.TELEOP_INPUT:
                    flags = link.LAYOUT[p.type].unpack(p.payload)[2]
                    host_r1 = bool(flags & link.R1)
                    if host_r1 != (self.cycle is not None):
                        raise RuntimeError("unexpected R1")
                self.send(p.type, p.payload)""",
    )
    change(
        runner,
        "except (RuntimeError, OSError, ValueError) as exc:",
        "except Exception as exc:",
    )
    change(
        runner, "self.error = str(exc)", "self.error = str(exc) or type(exc).__name__"
    )
    change(
        runner,
        '"trial_rpm_limit": TRIAL_RPM,',
        """**(self.cycle.info if self.cycle else ROWS[0]),
                            "preset": PRESET, "host_r1":host_r1,
                            "pad_r1":reading[1] if reading else None,
                            "events":self.cycle.events if self.cycle else [],""",
    )
    change(
        runner,
        'if getattr(self,"shown_round",0)!=self.cycle.index:',
        'if getattr(self,"shown_round",0)!=self.cycle.index:\n                    self.get_logger().info(str(self.cycle.info))',
    )
    change(
        pkg / "trial_recorder_node.py",
        '"rounds": row["rounds"],',
        """**{k:row[k] for k in ("preset","condition","condition_index","condition_round","events")},
            "rounds": row["rounds"],""",
    )
    for p in pkg.glob("*.py"):
        compile(p.read_text(), str(p), "exec")


def build(root, guard, out):
    binary = guard / "firmware/build/canonical-can" / BIN
    if (
        digest(binary)
        != "f5d90939b7090c05cf6634f54f95a6313404252d5d602eb20f287a916591a17c"
        or binary.with_suffix(".build_id").read_text()[:8] != "88922300"
    ):
        raise ValueError("駆動A不一致")
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        base = Path(tmp) / "base"
        rpm_trials.build(root, base)
        stage = Path(tmp) / "multi"
        for name, table in PRESETS.items():
            dest = stage / name
            shutil.copytree(base / "rpm30", dest)
            generate(root, dest, name, table)
        sources = []
        for module in (
            "dev_drive.py",
            "dev_polarity.py",
            "trace_v3.py",
            "tape_cycle.py",
            "link/dsd_link.py",
        ):
            src = root / "tools" / module
            sources.append(f"{digest(src)}  tools/{module}\n")
        (stage / "SOURCE_SHA256").write_text("".join(sources))
        launch = stage / "multi.launch.py"
        shutil.copy(root / "ros2_ws/src/dsd_ros2/launch/roundtrip.launch.py", launch)
        change(launch, "cross-cycle-", "multi-a-")
        # 記録はmulti_run.shが用意するメモリ上の場所へ。未設定なら起動しない。
        change(
            launch,
            'folder = root / ".local/firmware/tests" / run_id',
            'folder = Path(os.environ["DSD_RECORD_DIR"]) / run_id',
        )
        change(
            launch,
            '    execute = arg("execute") == "true"',
            """    execute = arg("execute") == "true"
    from importlib.util import find_spec
    from hashlib import sha256
    directory = Path(__file__).resolve().parent
    name = os.environ["DSD_MULTI"]
    if name not in ("hold","repeat30","speeds","all"):
        raise ValueError("プリセット不明")
    if Path(find_spec("dsd_ros2").origin).resolve().parent != directory/name/"dsd_ros2":
        raise ValueError("試験用ROSコピー不一致")
    for line in (directory/"SOURCE_SHA256").read_text().splitlines():
        expected, path = line.split()
        source = Path(find_spec(path[:-3].replace("/",".")).origin)
        if sha256(source.read_bytes()).hexdigest()!=expected:
            raise ValueError(f"試験用ソース不一致 {source}")""",
        )
        compile(launch.read_text(), str(launch), "exec")
        for file in ("multi_check.py", "multi_ros_check.py", "multi_run.sh"):
            shutil.copy(HERE / file, stage)
        ob = stage / "ob_check.py"
        shutil.copy(HERE.parent / "ob_demo.py", ob)
        change(
            ob,
            "    target = read_image(central).tag",
            """    if args.mode!="check" or args.verify_turn_handoff or args.candidate_r8:
        raise ValueError("点検専用")
    target = 0x91FA9B2E""",
        )
        change(
            ob,
            '    expected = [f"{read_image(DRIVE).tag:08x}"] * 3 + [f"{read_image(odom).tag:08x}"]',
            '    expected = ["88922300"] * 3 + ["9e08a46f"]',
        )
        compile(ob.read_text(), str(ob), "exec")
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        (stage / "SHA256SUMS").write_text(
            "".join(f"{digest(p)}  {p.relative_to(stage)}\n" for p in files)
        )
        stage.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "guard", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    build(args.root, args.guard, args.out)
