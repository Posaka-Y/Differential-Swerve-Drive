"""Replay test_axle_gpu with only drive tread geometry changed, under gpu.lock."""

import runpy
import sys
from unittest.mock import patch

import field_lab
import lab_batch
from twin_lab import round_contacts

build = lab_batch.build_scene


def scene(stage, asset, cases):
    result = build(stage, asset, cases)
    round_contacts(
        stage, [{"round_treads": True, "params": {"radius_m": 0.034}}] * len(cases)
    )
    return result


if __name__ == "__main__":
    if "--no-roller-force" in sys.argv:
        field_lab.BASE = field_lab.BASE | {"roller_mu": 0.0}
    with patch.object(lab_batch, "build_scene", scene):
        runpy.run_module("test_axle_gpu", run_name="__main__")
