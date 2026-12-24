"""Synthetic holdouts only. Never decode a sealed lap in presubmit."""

import time

import night25 as n
import numpy as np
import pytest
from night25_cut import DECEL, coast
from night25_model import combinations


def row(x):
    return {
        "yaw": x,
        "steer95": x,
        "position": x,
        "lag": 125.0,
        "guard": 30.0,
        "start": 0,
        "rotation": x,
        "correction": 0,
        "peak": x,
        "jump": 0.11,
    }


def test_gates():
    assert n.relative([row(1)], [row(3)], [row(2)]).max() == 0.5
    assert n.relative([row(1)], [row(3)], [row(2.001)]).max() > 0.5
    for k, limit in zip(n.KEYS, n.LIMIT):
        r = dict(row(0), **{k: 0})
        assert n.validate([r], [dict(r, **{k: limit})])
        assert not n.validate([r], [dict(r, **{k: limit + 0.00001})])
    assert not n.eligible([row(2)] * 3, [row(1)] * 3, 1.0)
    assert n.eligible([row(2)] * 3, [row(1)] * 3, 0.99)
    assert not n.eligible([row(2)] * 3, [row(1), row(1), row(2.01)], 0.99)
    with pytest.raises(ValueError):
        n.matrix([row(float("nan"))])
    for name in n.HOLD:
        with pytest.raises(ValueError, match="sealed"):
            n.measure(name, 1)
    assert list(combinations([[{"a": 1}], [{"b": 2}]])) == [{"a": 1, "b": 2}]


@pytest.mark.parametrize("stop", [1, 2, 3, 4, 5])
def test_mini(monkeypatch, tmp_path, stop):
    c = n.Campaign(tmp_path, tmp_path, [time.time() + 30] * 5, api=False)
    monkeypatch.setattr(c, "prepare", lambda: None)
    monkeypatch.setattr(n, "GROUPS", {"a": [{"play": 0.1}], "b": [{"tau": 0.01}]})
    monkeypatch.setattr(n, "AXES", ((2, 4), (1.0, 0.8), (1.0,), (6.0,), (40,)))
    stages = []

    def work(label, kind, args):
        stages.append(c.report["stage"])
        if kind == "data":
            return [dict(row(1), name=name) for name, _ in args]
        ans = []
        for d, p, ctrl in args:
            if ctrl is None:
                val = (
                    3
                    if not p
                    else 2.1
                    if stop == 1
                    else 1.6
                    if stop == 2 and label == "score"
                    else 1.1
                )
            else:
                val = 2 if ctrl == n.CURRENT or stop == 3 else 1
            ans.append(row(val))
        return ans

    monkeypatch.setattr(c, "work", work)

    def lab(controls, deadline):
        return [
            dict(
                row(2 if i == 0 else 1),
                control=v,
                route=r,
                reason="settled",
                failed=stop == 4,
            )
            for r in n.ROUTES
            for i, v in enumerate(controls)
        ]

    monkeypatch.setattr(n, "batch", lab)
    c.run()
    assert c.report["stage"] == min(stop, 4)
    assert c.report["passed"] == (stop == 5)
    assert max(stages) == min(stop, 3)
    assert (tmp_path / "README.md").exists()


def fake_route(i, j):
    if i:
        time.sleep(2)
    return {"ok": j}


def test_resume_deadline(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "check_route", fake_route)
    c = n.Campaign(tmp_path, tmp_path, [time.time() + 0.5] * 5, workers=1, api=False)
    with pytest.raises(TimeoutError):
        c.work("case", "route", [(0, 1), (1, 2)])
    (file,) = (tmp_path / "cases").glob("*.json")
    stamp = file.stat().st_mtime_ns
    c.deadlines = [time.time() + 5] * 5
    assert c.work("case", "route", [(0, 1), (1, 2)]) == [{"ok": 1}, {"ok": 2}]
    assert stamp == file.stat().st_mtime_ns


def test_coast():
    assert 0.79 * 0.31 + 0.5 * DECEL * 0.31**2 == pytest.approx(0.275)
    x = np.arange(20) * 0.005 + 4.5 + 2.48j
    all_off = coast(x, False)
    one = coast(x, True)
    assert np.allclose(all_off[:, 4], 0.5 / DECEL, atol=0.002)
    assert np.all(one[:, 4] < all_off[:, 4])


def test_counts():
    assert sum(map(len, n.GROUPS.values())) == 45
    assert len(list(n.itertools.product(*n.AXES))) == 162
