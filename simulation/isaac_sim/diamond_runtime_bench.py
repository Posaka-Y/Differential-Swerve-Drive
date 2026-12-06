"""Time the opening replay from the repository root using the Isaac Sim Python environment."""

from time import perf_counter as clock

start = clock()
import json
from pathlib import Path
import numpy as np
from diamond_planner import solve, align_modules
from diamond_clearance import layout_check

imports = clock() - start
base = Path("tmp/diamond-runtime")
base.mkdir(parents=True, exist_ok=True)
t = clock()
routes = json.loads(
    Path("simulation/isaac_sim/opening_four_ball_plan.json").read_text()
)["route"]
accept = layout_check(
    Path("tmp/four-ball-entry/integration-six-repeat/trace.jsonl"),
    Path("tmp/upper-path/host/libupper_arm_path.so"),
)
init = clock() - t
with (base / "samples.jsonl").open("w") as log:
    for n in range(5):
        for rpm in (60, 422.1):
            for opt in (False, True) if n % 2 == 0 else (True, False):
                prev = np.radians([-90.0] * 3)
                rows = []
                legs = []
                t0 = clock()
                for action in routes:
                    for loaded, seg in enumerate(action["legs"]):
                        t = clock()
                        result = solve(seg["path"], rpm, optimize_shape=opt)
                        prev = align_modules(result, prev, rpm)
                        leg = dict(ball=action["ball"], loaded=bool(loaded), **result)
                        tc = clock()
                        assert accept(leg)
                        te = clock()
                        rows.append(
                            dict(
                                ball=action["ball"],
                                loaded=loaded,
                                solve=tc - t,
                                cad=te - tc,
                                total=te - t,
                                move=result["duration_s"]
                                + result.get("presteer", {}).get("duration_s", 0),
                            )
                        )
                        legs.append(leg)
                t = clock()
                (base / "last.json").write_text(
                    json.dumps(
                        dict(
                            motor_limit_rpm=rpm, static_layout_checked=True, legs=legs
                        ),
                        allow_nan=False,
                    )
                )
                end = clock()
                log.write(
                    json.dumps(
                        dict(
                            n=n,
                            rpm=rpm,
                            opt=opt,
                            imports=imports,
                            init=init,
                            total=end - t0,
                            output=end - t,
                            legs=rows,
                        )
                    )
                    + "\n"
                )
                log.flush()
