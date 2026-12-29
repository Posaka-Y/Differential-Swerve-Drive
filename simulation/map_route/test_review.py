"""Independently verify the map converter and both offline scenarios."""

import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image
import numpy as np
from scipy.spatial import cKDTree

from simulation.map_route.build import competition, read_map

HERE = Path(__file__).resolve().parent


def run(scenario, success=True):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "scenario.json"
        path.write_text(json.dumps(scenario))
        cmd = ["node", str(HERE / "plan.js"), str(path)]
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if success:
            if completed.returncode:
                raise AssertionError(completed.stderr)
            return json.loads(completed.stdout)
        if completed.returncode == 0 or completed.stdout:
            raise AssertionError("Blocked plan must fail without emitting a route")
        return completed.stderr


def independent_bound(scenario, result):
    # Sample at <= 2 mm. Bound between samples and to full occupied squares.
    m = scenario["map"]
    res = m["resolution"]
    w, h = m["width"], m["height"]
    values, count = np.array(m["runs"]).T
    blocked = np.repeat(values, count).reshape(h, w) != 2
    rows, cols = np.where(np.pad(blocked, 1, constant_values=True))
    centers = np.stack((cols - 0.5, rows - 0.5), axis=1) * res
    vertices = np.array(result["samples"])[:, 1:3]
    dense = np.concatenate(
        [
            np.linspace(a, b, max(2, math.ceil(math.dist(a, b) / 0.002) + 1))
            for a, b in zip(vertices, vertices[1:])
        ]
    )
    x, y, angle = m["origin"]
    c, s = math.cos(angle), math.sin(angle)
    local = (dense - [x, y]) @ np.array([[c, -s], [s, c]])
    lower = cKDTree(centers).query(local)[0].min() - res / math.sqrt(2) - 0.001
    for x, y, radius in scenario["obstacles"]:
        # Analytic distance from every segment to the disk centre.
        delta = np.diff(vertices, axis=0)
        rel = np.array([x, y]) - vertices[:-1]
        amount = np.clip((rel * delta).sum(axis=1) / (delta * delta).sum(axis=1), 0, 1)
        lower = min(lower, np.linalg.norm(rel - amount[:, None] * delta, axis=1).min() - radius)
    return lower - result["options"]["radius"]


class ReviewTests(unittest.TestCase):
    def test_convert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new("L", (3, 2))
            image.putdata([0, 205, 254, 255, 0, 205])
            image.save(root / "grid.pgm")
            path = root / "map.yaml"
            for negate in (0, 1):
                path.write_text(f"""image: grid.pgm
origin: [-2, 3, 0.7]
resolution: 0.01
negate: {negate}
occupied_thresh: 0.65
free_thresh: 0.196
""")
                grid = read_map(path)
                self.assertEqual(grid["origin"], [-2, 3, 0.7])
                cells = [v for v, n in grid["runs"] for _ in range(n)]
                self.assertEqual(cells, [0, 2, 0, 2, 0, 0] if negate else [2, 0, 1, 0, 1, 2])

    def check_route(self, scenario):
        result = run(scenario)
        self.assertEqual(result["map_sha256"], scenario["map"]["sha256"])
        self.assertGreaterEqual(independent_bound(scenario, result), result["options"]["margin"])
        self.assertGreaterEqual(result["margin_m"], result["options"]["margin"])
        for row, key in [(result["samples"][0], "start"), (result["samples"][-1], "goal")]:
            x, y, yaw = scenario[key]
            np.testing.assert_allclose(row[1:3], [x, y], atol=1e-9)
            self.assertAlmostEqual(math.remainder(row[3] - yaw, 360), 0)
            self.assertEqual(row[-1], 0)
        return result

    def test_lidar(self):
        scenario = json.loads((HERE / "lidar-20261204.json").read_text())
        result = self.check_route(scenario)
        self.assertGreater(result["distance_m"], 3)
        self.assertGreater(result["candidate_count"], 1)
        scenario["obstacles"] = []
        self.assertAlmostEqual(self.check_route(scenario)["distance_m"], 3)

    def test_field(self):
        scenario = competition()
        result = self.check_route(scenario)
        self.assertGreater(
            result["distance_m"], math.dist(scenario["start"][:2], scenario["goal"][:2])
        )
        scenario["obstacles"].append([2.02, 2.48, 0.15])
        self.assertIn("経路", run(scenario, False))
        scenario["obstacles"].pop()
        scenario["start"], scenario["goal"] = scenario["goal"], scenario["start"]
        self.check_route(scenario)


if __name__ == "__main__":
    unittest.main()
