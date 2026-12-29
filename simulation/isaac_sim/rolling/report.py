"""Archive small review data and a self-contained two-view replay, excluding raw frames."""

import argparse
import base64
import json
import math
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def replay(work, key):
    data = read(work / (key + ".json"))
    row = data["result"]
    end = row["time_s"]
    pictures = []
    for i in range(math.ceil(end * 8) + 1):
        image = (work / "strip" / f"{key}-{i}.webp").read_bytes()
        pictures.append(base64.b64encode(image).decode("ascii"))
    positions = [
        [
            round(math.dist(s["tip"][:2], s["ball"][:2]) * 1000, 1),
            round(max(0.0, s["ball"][2] - 0.0325) * 1000, 1),
        ]
        for s in data["samples"]
    ]
    events = [[round(t * 1000), row["reason"] if p in ("skip", "stop") else p] for t, p in row["events"]]
    return {"end": round(end * 1000), "frames": pictures, "events": events, "positions": positions}


def build(work, out):
    out.mkdir(parents=True, exist_ok=True)
    scores = {k: read(work / (k + ".json")) for k in ("camera", "optics", "surfaces", "sweep")}
    counts = {}
    for group in ("radial", "shorter_reach", "jitter", "slow", "slow_short"):
        rows = scores["sweep"][group]
        if len(rows) != 7 or any(r["n"] != 100 for r in rows.values()):
            raise ValueError("run the full speed sweep before exporting")
        counts[group] = {v: r["carried"] for v, r in rows.items()}
    wanted = {
        "outward": None,
        "diagonal": None,
        "straight": None,
        "fast": "reach",
        "rest": None,
        "empty": "empty",
        "dropped": "dropped",
        "crossing": "ambiguous",
        "wrong": "lost",
        "inward": None,
        "sideways": None,
        "capped": None,
        "obscured": "lost",
    }
    for key, reason in wanted.items():
        s = scores["camera"][key]
        if s["success"] != (reason is None) or s["reason"] != reason:
            raise ValueError(f"changed camera result for {key}, review before publishing")
    if len(scores["optics"]) != 112 or any(s["lifted"] for s in scores["optics"]):
        raise ValueError("missing edge checks or false lift indication on a floor ball")
    if any(len(scores["surfaces"][surface]) != 15 for surface in ("native", "plane")):
        raise ValueError("missing PhysX rollouts")
    clips = {k: replay(work, k) for k in ("straight", "outward", "fast", "diagonal", "empty", "dropped")}
    data = json.dumps({"clips": clips, "counts": counts}, separators=(",", ":"), allow_nan=False)
    page = Path(__file__).with_name("review.html").read_text().replace("__REPLAY_DATA__", data)
    (out / "index.html").write_text(page)
    (out / "results.json").write_text(json.dumps(scores, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    build(args.work, args.out)
