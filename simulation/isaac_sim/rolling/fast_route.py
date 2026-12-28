"""C++17 accelerated route selection wrapper (ctypes) for rolling supply pickup.

Provides a drop-in replacement ``choose_fast`` matching ``search_route.choose``
and a non-blocking ``AsyncRouteWorker`` for 1 ms real-time control loops.
"""

from __future__ import annotations

import ctypes
import math
import os
import weakref
from pathlib import Path

import numpy as np
from scipy.interpolate import BPoly

from .approach import R_PICK, SCAN_END
from .search_route import Footprint, Rendezvous, obstacles

ROLLING_LUT_SIZE = 1440
ROLLING_MAX_TRACKS = 32
ROLLING_MAX_OBSTACLES = 64

_DEFAULT_LIB_PATH = Path(__file__).resolve().parent / "cpp" / "build" / "librolling_route_fast.so"


class RollingCue(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("vx", ctypes.c_double),
        ("vy", ctypes.c_double),
        ("stamp", ctypes.c_double),
        ("rms", ctypes.c_double),
        ("margin", ctypes.c_double),
    ]


class RollingCandidate(ctypes.Structure):
    _fields_ = [
        ("cue", RollingCue),
        ("sigma_v", ctypes.c_double),
        ("obstacle_index", ctypes.c_int32),
        ("track_index", ctypes.c_int32),
    ]


class RollingFootprint(ctypes.Structure):
    _fields_ = [
        ("support", ctypes.c_double * ROLLING_LUT_SIZE),
        ("radius", ctypes.c_double * ROLLING_LUT_SIZE),
    ]


class RollingSearchRequest(ctypes.Structure):
    _fields_ = [
        ("scan_end", ctypes.c_double),
        ("scan_end_state", (ctypes.c_double * 3) * 3),
        ("reach", ctypes.c_double),
        ("side", ctypes.c_double),
        ("reserve_motion", ctypes.c_int32),
        ("num_candidates", ctypes.c_int32),
        ("num_obstacles", ctypes.c_int32),
        ("candidates", RollingCandidate * ROLLING_MAX_TRACKS),
        ("obstacles", RollingCue * ROLLING_MAX_OBSTACLES),
    ]


class RollingSearchResult(ctypes.Structure):
    _fields_ = [
        ("found", ctypes.c_int32),
        ("candidate_index", ctypes.c_int32),
        ("track_index", ctypes.c_int32),
        ("turn_index", ctypes.c_int32),
        ("has_via", ctypes.c_int32),
        ("outside", ctypes.c_int32),
        ("via_shift_index", ctypes.c_int32),
        ("entry_shift_index", ctypes.c_int32),
        ("finish_shift_index", ctypes.c_int32),
        ("angle_deg", ctypes.c_double),
        ("spin", ctypes.c_double),
        ("cost", ctypes.c_double),
        ("away", ctypes.c_double),
        ("focus", ctypes.c_double),
        ("exit_t", ctypes.c_double),
        ("gate", ctypes.c_double),
        ("end_t", ctypes.c_double),
        ("via_end_t", ctypes.c_double),
        ("via_c", (ctypes.c_double * 3) * 7),
        ("entry_c", (ctypes.c_double * 3) * 7),
        ("finish_c", (ctypes.c_double * 3) * 7),
        ("trench_c", (ctypes.c_double * 3) * 6),
        ("solve_us", ctypes.c_double),
    ]


_LIB_CACHE: dict[Path, ctypes.CDLL] = {}
_FOOTPRINT_CACHE: dict[int, tuple[weakref.ref, Footprint, RollingFootprint]] = {}


def load_library(lib_path: str | Path | None = None) -> ctypes.CDLL:
    """Load librolling_route_fast.so and configure ctypes signatures."""
    if lib_path is None:
        env = os.environ.get("ROLLING_ROUTE_FAST_LIB")
        path = Path(env) if env else _DEFAULT_LIB_PATH
    else:
        path = Path(lib_path)
    path = path.resolve()
    cached = _LIB_CACHE.get(path)
    if cached is not None:
        return cached
    if not path.is_file():
        raise FileNotFoundError(
            f"Shared library not found: {path}. Build it with:\n"
            f"  cmake -S simulation/isaac_sim/rolling/cpp -B simulation/isaac_sim/rolling/cpp/build -DCMAKE_BUILD_TYPE=Release\n"
            f"  cmake --build simulation/isaac_sim/rolling/cpp/build -j4"
        )
    lib = ctypes.CDLL(str(path))
    lib.rolling_route_choose.argtypes = [
        ctypes.POINTER(RollingSearchRequest),
        ctypes.POINTER(RollingFootprint),
        ctypes.POINTER(RollingSearchResult),
    ]
    lib.rolling_route_choose.restype = ctypes.c_int

    lib.rolling_async_create.argtypes = [ctypes.POINTER(RollingFootprint)]
    lib.rolling_async_create.restype = ctypes.c_void_p

    lib.rolling_async_destroy.argtypes = [ctypes.c_void_p]
    lib.rolling_async_destroy.restype = None

    lib.rolling_async_submit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(RollingSearchRequest),
    ]
    lib.rolling_async_submit.restype = ctypes.c_int

    lib.rolling_async_poll.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(RollingSearchResult),
    ]
    lib.rolling_async_poll.restype = ctypes.c_int

    _LIB_CACHE[path] = lib
    return lib


def get_footprint(robot) -> tuple[Footprint, RollingFootprint]:
    """Return cached (Footprint, RollingFootprint) pair for a Robot instance."""
    key = id(robot)
    entry = _FOOTPRINT_CACHE.get(key)
    if entry is not None and entry[0]() is robot:
        return entry[1], entry[2]
    hull = Footprint(robot)
    fp = RollingFootprint()
    support = np.ascontiguousarray(hull.support, dtype=np.float64)
    radius = np.ascontiguousarray(hull.radius, dtype=np.float64)
    ctypes.memmove(fp.support, support.ctypes.data, ROLLING_LUT_SIZE * ctypes.sizeof(ctypes.c_double))
    ctypes.memmove(fp.radius, radius.ctypes.data, ROLLING_LUT_SIZE * ctypes.sizeof(ctypes.c_double))
    try:
        ref = weakref.ref(robot)
        _FOOTPRINT_CACHE[key] = (ref, hull, fp)
    except TypeError:
        pass
    return hull, fp


def _cue_to_c(cue) -> RollingCue:
    return RollingCue(
        float(cue.xy[0]),
        float(cue.xy[1]),
        float(cue.velocity[0]),
        float(cue.velocity[1]),
        float(cue.stamp),
        float(cue.rms),
        float(cue.margin),
    )


def build_request(scan, tracks, robot, as_of=SCAN_END, *, reserve_motion=False):
    """Pack Python scan/tracks/robot into a C RollingSearchRequest."""
    cand_tracks = tracks.candidates(as_of)
    others = obstacles(tracks, robot)

    req = RollingSearchRequest()
    scan_end = float(scan.x[-1])
    req.scan_end = scan_end
    for order in range(3):
        val = scan(scan_end, order)
        for d in range(3):
            req.scan_end_state[order][d] = float(val[d])
    req.reach = float(robot.reach0 + R_PICK)
    req.side = float(robot.side)
    req.reserve_motion = 1 if reserve_motion else 0

    nobs = min(len(others), ROLLING_MAX_OBSTACLES)
    req.num_obstacles = nobs
    obs_id_map: dict[int, int] = {}
    for i in range(nobs):
        obs = others[i]
        req.obstacles[i] = _cue_to_c(obs)
        obs_id_map[id(obs)] = i

    ncand = min(len(cand_tracks), ROLLING_MAX_TRACKS)
    req.num_candidates = ncand
    for i in range(ncand):
        tr = cand_tracks[i]
        req.candidates[i] = RollingCandidate(
            cue=_cue_to_c(tr.cue),
            sigma_v=float(tr.sigma_v),
            obstacle_index=obs_id_map.get(id(tr.cue), -1),
            track_index=i,
        )
    return req, cand_tracks, others


def reconstruct_rendezvous(scan, cand_tracks, others, hull, robot, res: RollingSearchResult):
    """Build a search_route.Rendezvous instance from a C RollingSearchResult."""
    if not res.found:
        return None, None
    track = cand_tracks[res.track_index]
    cue = track.cue

    via_bpoly = None
    if res.has_via:
        via_c = np.ctypeslib.as_array(res.via_c).copy()
        via_bpoly = BPoly(via_c[:, None, :], [float(scan.x[-1]), float(res.via_end_t)])

    plan = Rendezvous(
        scan,
        cue,
        robot.reach0 + R_PICK,
        robot.side,
        float(res.angle_deg),
        float(res.spin),
        hull,
        via_bpoly,
    )
    plan.neighbors = [c for c in others if c is not cue]

    entry_c = np.ctypeslib.as_array(res.entry_c).copy()
    if via_bpoly is not None:
        plan.entry = BPoly(
            np.concatenate([via_bpoly.c, entry_c[:, None, :]], axis=1),
            [float(scan.x[-1]), float(res.via_end_t), float(res.focus)],
        )
    else:
        plan.entry = BPoly(entry_c[:, None, :], [float(scan.x[-1]), float(res.focus)])

    finish_c = np.ctypeslib.as_array(res.finish_c).copy()
    plan.finish = BPoly(finish_c[:, None, :], [float(res.exit_t), float(res.gate)])

    trench_c = np.ctypeslib.as_array(res.trench_c).copy()
    plan.trench = BPoly(trench_c[:, None, :], [float(res.gate), float(res.end_t)])
    return track, plan


def choose_fast(
    scan,
    tracks,
    robot,
    as_of=SCAN_END,
    *,
    reserve_motion=False,
    lib_path: str | Path | None = None,
    return_meta: bool = False,
):
    """Drop-in C++ accelerated replacement for ``search_route.choose``."""
    lib = load_library(lib_path)
    hull, fp = get_footprint(robot)
    req, cand_tracks, others = build_request(scan, tracks, robot, as_of, reserve_motion=reserve_motion)
    res = RollingSearchResult()
    rc = lib.rolling_route_choose(ctypes.byref(req), ctypes.byref(fp), ctypes.byref(res))
    if rc != 0:
        raise RuntimeError(f"rolling_route_choose failed with code {rc}")
    track, plan = reconstruct_rendezvous(scan, cand_tracks, others, hull, robot, res)
    if return_meta:
        return track, plan, res
    return track, plan


class AsyncRouteWorker:
    """Non-blocking background route planner backed by a C++ worker thread."""

    def __init__(self, robot, lib_path: str | Path | None = None):
        self._lib = load_library(lib_path)
        self._robot = robot
        self._hull, self._fp = get_footprint(robot)
        self._handle = self._lib.rolling_async_create(ctypes.byref(self._fp))
        if not self._handle:
            raise RuntimeError("Failed to create RollingAsyncPlanner")
        self._pending_ctx: dict[int, tuple] = {}

    def submit(self, request_id: int, scan, tracks, as_of=SCAN_END, *, reserve_motion=False) -> bool:
        req, cand_tracks, others = build_request(
            scan, tracks, self._robot, as_of, reserve_motion=reserve_motion
        )
        ok = self._lib.rolling_async_submit(self._handle, ctypes.c_uint64(request_id), ctypes.byref(req))
        if ok:
            self._pending_ctx[request_id] = (scan, cand_tracks, others)
            return True
        return False

    def poll(self):
        """Return (request_id, track, plan, result) if ready, else None."""
        out_id = ctypes.c_uint64(0)
        res = RollingSearchResult()
        if not self._lib.rolling_async_poll(self._handle, ctypes.byref(out_id), ctypes.byref(res)):
            return None
        rid = int(out_id.value)
        scan, cand_tracks, others = self._pending_ctx.pop(rid)
        track, plan = reconstruct_rendezvous(scan, cand_tracks, others, self._hull, self._robot, res)
        return rid, track, plan, res

    def close(self):
        if getattr(self, "_handle", None):
            self._lib.rolling_async_destroy(self._handle)
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def __del__(self):
        self.close()
