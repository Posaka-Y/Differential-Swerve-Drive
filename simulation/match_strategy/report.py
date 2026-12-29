"""Create a portable review with selected deterministic counterfactual replays."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, replace
from pathlib import Path

from .calibrated import RIVALS
from .counter import DIRECT
from .engine import CLEAN, Match
from .experiment import HOLDOUT, OPPONENTS, play_case, write
from .geometry import COURSE, LANES
from .planner import BASE, CAP, Policy, estimates
from .points import Practice

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text())


def compact(row, trace):
    # Stage changes and cargo changes are instantaneous. Keep them separate
    # from the continuously interpolated path, including an interrupted leg.
    states = []
    floor = [{}, {}]
    changes = []
    for s in trace["states"]:
        teams = []
        for k, t in enumerate(s["teams"]):
            for n in sorted(set(floor[k]) | set(t["floor"])):
                pos = t["floor"].get(n)
                if pos != floor[k].get(n):
                    changes.append([s["t"], k, n, pos])
            floor[k] = t["floor"]
            teams.append([t["bank"], t["lifts"], t["held"]])
        frames = [[*v["p"], v["held"], [x[0] for x in v["balls"]]] for v in s["fronts"]]
        vec = [s["score"], teams, frames]
        if not states or states[-1][1:] != vec:
            states.append([s["t"], *vec])
    actions = []
    for path in trace["actions"]:
        out = []
        for a in path:
            out.append(
                [
                    a["t"],
                    a["end"],
                    a["duration"],
                    a["name"],
                    a["i"],
                    a["ball"],
                    a["path"],
                ]
            )
        actions.append(out)
    events = [[e["t"], e["s"], e["kind"], e.get("lane"), e.get("ball")] for e in trace["events"]]
    return {
        "row": row,
        "states": states,
        "floor": changes,
        "actions": actions,
        "events": events,
        "end": trace["states"][-1]["t"],
    }


def round_data(v):
    if isinstance(v, dict):
        return {k: round_data(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [round_data(x) for x in v]
    if isinstance(v, float):
        return round(v, 5)
    return v


def examples(j, counter):
    choice = Policy(**j["winner"])
    bid = Policy(**j["holdout"]["possession"]["policy"])
    actual = counter["recorded"]
    waiting = Policy(**actual["winner"])
    no_stage = replace(waiting, stage_wait=0)
    cases = []

    def match(name, player, number, at, note, seed=HOLDOUT, rivals=OPPONENTS):
        row, replay = play_case(player, seed, number, rivals, trace=True)
        row.update(label=name, at=at, note=note)
        cases.append(compact(row, replay))

    def solo(name, player, side, at, note):
        game = Match(player, None, 0, side, CLEAN, True)
        end = game.play()
        row = {
            "side": side,
            "label": name,
            "seed": None,
            "opponent": "idle",
            "result": "P" if end["early"] else "—",
            "note": note,
            "at": at,
        }
        cases.append(compact(row, game.replay()))

    def pair(a, b):
        cases[a]["row"]["alternative"] = b
        cases[b]["row"]["alternative"] = a

    seed = actual["paired"]["first_seed"]
    match(
        "奪還に先回り・赤",
        waiting,
        18,
        156.6,
        "相手が第2を設置。赤は自陣の入口手前で待ち、青が退出してから奪還する。",
        seed,
        RIVALS,
    )
    match(
        "同じ試合・先回りなし",
        no_stage,
        18,
        156.6,
        "相手が退出するまで第2を次の目標に選ばない場合。直前の例と同じ相手、同じ乱数。",
        seed,
        RIVALS,
    )
    pair(0, 1)
    score = replace(waiting, extra=0)
    for side in (0, 1):
        color = "青" if side else "赤"
        solo(
            "単独・" + color + "　100点案",
            score,
            side,
            64,
            "12/17のZ速度を使った時間試算。前半は2本とも球を入れ、後半は設置を優先。退出後は終了まで静止。",
        )
    for side in (0, 1):
        color = "青" if side else "赤"
        solo(
            "単独・" + color + "　短縮ポゼッション",
            DIRECT,
            side,
            42,
            "高速条件。球列の両端で回収する経路。青は赤の軌道を180°回転して使う。",
        )
    solo(
        "単独・赤　短縮前",
        bid,
        0,
        42,
        "高速条件。前の案と同じトレンチ順で、追加の4球をすべてスタート側から回収。",
    )
    pair(4, 6)
    solo(
        "単独・赤　35 mm/s 相当",
        Policy("cap", 2, "endgame", "clock", True, 2, cap35=True),
        0,
        105,
        "V3ソースのZ・R速度を適用した感度試算。θ軸は動かせると仮定。",
    )
    match(
        "先回りが裏目に出た例・青",
        waiting,
        515,
        143.6,
        "青は入口で待った後、第1で進路が詰まり第4へ。失敗が起こる列と、最後に球を入れる時間が変わる。",
        seed,
        RIVALS,
    )
    match(
        "同じ試合・待たずに別の列へ",
        no_stage,
        515,
        143.6,
        "先回りを使わず、他のフロントを優先。直前の例と同じ相手、同じ乱数。",
        seed,
        RIVALS,
    )
    pair(8, 9)
    match("奪還と再補給・青", choice, 27, 94, "高速・奪還型を相手にした例。固定順と同じ乱数で比較。")
    match("同じ試合・固定順の青", BASE, 27, 94, "順番を固定して毎回球を運んだ場合。")
    pair(10, 11)
    match("相手の搭載で退出・赤", choice, 68, 84.9, "相手が先に持ち上げた瞬間に、進入を中止して退出する。")
    match("測位を回復できず停止・赤", choice, 20, 126, "FULLの復帰を待てる時間を過ぎたため、赤は停止を維持。")
    match(
        "残り1秒で奪還を開始・赤",
        choice,
        62,
        179.9,
        "最終盤の持ち上げ時点に依存する例。実機での判定には余裕を取る。",
    )
    first = Practice(**{**asdict(score), "load": "all"}, loaded_first=1)
    solo(
        "単独・赤　95点案",
        first,
        0,
        80,
        "1本目にだけ球を入れ、残り3本を設置に集中。100点案と同時刻で比較できる。",
    )
    pair(2, 15)
    match(
        "青が退出を待たず奪還",
        waiting,
        190,
        98.7,
        "青が自陣ヘッド側から再搭載。赤は退出中。接地と相手の動作が分かる理想条件で、近接時の干渉は未評価。",
        seed,
        tuple(replace(r, retake_when="ground") for r in RIVALS),
    )
    match(
        "同じ試合・双方とも退出待ち",
        waiting,
        190,
        98.7,
        "青が赤の退出完了を待つ場合。前の例と同じ相手・外乱。",
        seed,
        RIVALS,
    )
    pair(16, 17)
    return round_data(cases)


def checks(work):
    table = []
    for name, side, kind in [
        ("red32", 0, "box"),
        ("blue32", 1, "box"),
        ("red-plane", 0, "plane"),
        ("blue-plane", 1, "plane"),
    ]:
        d = read(work / name / "summary.json")
        with (work / name / "trace.jsonl").open() as stream:
            rows = [json.loads(v) for v in stream]
        nominal = (1.787 if side == 0 else 5.213, 3.462)
        peak = 1000 * max(
            ((r["basket"][0] - nominal[0]) ** 2 + (r["basket"][1] - nominal[1]) ** 2) ** 0.5
            for r in rows
            if r["t_s"] < 11.65
        )
        table.append(
            {
                "side": side,
                "floor": kind,
                "success": d["success"],
                "max_before_drop_mm": round(peak, 4),
                "release_s": d.get("last_release_s"),
                "end_s": rows[-1]["t_s"],
                "camp_shift_mm": d.get("basket_shift_mm"),
                "stored": d.get("stored", []),
                "failure": d.get("failure"),
            }
        )
    physical = []
    for tag in ("standard", "short", "points"):
        for team in ("red", "blue"):
            d = read(work / f"{tag}-{team}" / "summary.json")
            if not d["success"] or not d["continuation"]["success"]:
                raise ValueError(f"Missing full replay {team}")
            physical.append(
                {
                    "side": team,
                    "test": tag,
                    "opening": d["releases"],
                    "audit": d["audit"],
                    **d["continuation"],
                }
            )
    return {
        "physical": physical,
        "opening_controls": table,
        "idle": read(work / "idle.json"),
        "checks": read(work / "audit.json"),
        "timing": read(HERE / "zr35.json"),
        "recorded": read(HERE / "recorded.json"),
        "loaded_test": read(work / "loaded.json"),
        "gate": read(work / "gate.json"),
        "practice": read(work / "points.json"),
    }


def report(run, work, out, rates, counter, encounter):
    out.mkdir(exist_ok=True, parents=True)
    study = read(run / "summary.json")
    deeper = read(run / "depth.json")
    evidence = checks(work)
    matched = read(rates / "summary.json")
    challenge = read(counter / "summary.json")
    if study["holdout"]["chosen"]["metrics"]["n"] != 1000:
        raise ValueError("the case study uses exactly 1000 matched seeds")
    if study["course_hash"] != hashlib.sha256((HERE / "course.json").read_bytes()).hexdigest():
        raise ValueError("course changed since tournament")
    selected = Policy(**study["winner"])
    windows = []
    for cap in (False, True):
        for take in (False, True):
            duration, bonus = estimates(LANES[2], take, True, False, CAP if cap else None)
            base = duration + selected.rim_delay + (0.35 if take else 0.0)
            windows.append(
                {
                    "cap35": cap,
                    "retake": take,
                    "place_s": round(base, 2),
                    "loaded_s": round(base + bonus, 2),
                }
            )
    record = dict(
        conditions={k: study[k] for k in ("course_hash", "splits", "noise", "opponents", "challengers")},
        selected=study["winner"],
        estimated_campaign=matched,
        counter=challenge,
        geometry=study["geometry"],
        diagnosis=study["diagnosis"],
        nominal=study["solo"],
        time_windows=windows,
        held_out={
            k: {"metrics": v["metrics"], "policy": v["policy"], "shift": v["paired_to_chosen"]}
            for k, v in study["holdout"].items()
        },
        opponent=study["holdout"]["chosen"]["versus"],
        noise=study["holdout"]["chosen"]["noise"],
        colors=study["holdout"]["chosen"]["colors"],
        other_opponents={k: v["metrics"] for k, v in study["challenge"].items()},
        sweep={
            k: deeper[k]
            for k in (
                "n",
                "fastest",
                "replayed",
                "tied_fastest",
                "best_fixed_first",
                "slowest",
                "extra_wait",
                "solo_trials",
                "cap_pick",
            )
        },
        round_robin=[
            {"a": a, "b": b, "win": m["wins"], "loss": m["losses"], "judge": m["judge"]}
            for a, b, m in deeper["matrix"]
        ],
        cap35={
            d["policy"]["name"]: {"metrics": d["result"], "clean": d["clear"]} for d in deeper["cap_holdout"]
        },
        **evidence,
    )
    record["encounter"] = read(encounter / "summary.json")
    write(out / "results.json", record)
    write_page(out, study, record["cap35"], challenge, evidence["gate"], record["encounter"])


def write_page(out, study, cap, challenge, gate, encounter):
    # Keep this file portable: no dependency on a local server, network or raw recordings.
    data = {
        "cap": cap,
        "encounter": {k: v["matched"] for k, v in encounter.items()},
        "cases": examples(study, challenge),
        "drills": gate["drills"],
        "series": {
            k: {
                split: {name: x["metrics"] for name, x in v[split]["results"].items()}
                for split in ("paired", "other", "mirror")
            }
            for k, v in challenge.items()
            if k in ("fast", "recorded")
        },
        "rivals": challenge["recorded"]["paired"]["rivals"],
        "self_play": gate["self_play"],
        "walls": COURSE["walls"],
        "lanes": [g["y"] for g in LANES],
        "shape": COURSE["hulls"]["low"],
    }
    source = (HERE / "review.html").read_text()
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    (out / "index.html").write_text(source.replace("/*RECORDS*/", payload))
    # Keep the manual operator board available from a file:// review, too.
    board = HERE.parents[1] / "tools/health_monitor/opponent.html"
    (out / "opponent.html").write_bytes(board.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--counter", type=Path, required=True)
    parser.add_argument("--rates", type=Path, required=True)
    parser.add_argument("--encounter", type=Path, required=True)
    args = parser.parse_args()
    report(args.run, args.work, args.out, args.rates, args.counter, args.encounter)
