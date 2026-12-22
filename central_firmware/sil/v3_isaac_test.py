"""Exercise the installed C ABI without Isaac or NumPy."""

import ctypes as ct
import math
import sys

lib = ct.CDLL(sys.argv[1])
F, P, T = ct.c_float, ct.c_void_p, ct.c_uint64
Vec = F * 3
Currents = ct.c_int16 * 6
lib.v3_sim_create.argtypes = [Vec] + [F] * 9
lib.v3_sim_create.restype = P
lib.v3_sim_destroy.argtypes = [P]
lib.v3_sim_destroy.restype = None
lib.v3_sim_arm_and_seed.argtypes = [P, T, Vec]
lib.v3_sim_push_chunk.argtypes = [P, T, ct.c_uint32, T, ct.POINTER(F), ct.c_int]
lib.v3_sim_step_1ms.argtypes = [P, T] + [F] * 6 + [Vec, Vec, Vec, Currents, Vec]


def check(vx, vy, omega):
    angles = Vec(60, 300, 180)
    steer = Vec()
    expected = []
    for i, angle in enumerate(angles):
        x = vx - omega * 0.25 * math.sin(math.radians(angle))
        y = vy + omega * 0.25 * math.cos(math.radians(angle))
        steer[i] = (-60, 60, 0)[i] + math.degrees(math.atan2(y, x))
        expected.append((1, -1, -1)[i] * min(600, math.hypot(x, y) * 60 / (math.tau * 0.0325)))
    ctx = lib.v3_sim_create(angles, 0, 0, 0, 0, 0, 0, .2, 1, 600)
    assert ctx and lib.v3_sim_arm_and_seed(ctx, 0, steer)
    seg = (F * 12)(60000, 0, vx, 0, 0, 0, vy, 0, 0, 0, omega, 0)
    raw, rpm = Currents(), Vec()
    for ms in range(46):
        if ms == 20:
            assert not lib.v3_sim_push_chunk(ctx, 20000, 1, 19000, seg, 1)
            assert lib.v3_sim_push_chunk(ctx, 20000, 1, 40500, seg, 1)
            assert not lib.v3_sim_push_chunk(ctx, 20000, 1, 40500, seg, 1)
        assert lib.v3_sim_step_1ms(ctx, ms * 1000, 0, 0, 0, 0, 0, 0, steer, Vec(), Vec(), raw, rpm)
        if ms < 45:
            assert not any(rpm)
    for i, target in enumerate(expected):
        assert abs(rpm[i] - target) < 0.002
        assert (raw[2 * i] - raw[2 * i + 1]) * target > 0
        assert abs(raw[2 * i] + raw[2 * i + 1]) < 2
    lib.v3_sim_destroy(ctx)


check(1, 0, 0)
check(0, 1, 0)
check(0, 0, 1)
check(3, 0, 0)


def delayed_stream(delay):
    """Identical scheduled commands for two arrival times, then a genuine underrun."""
    ctx = lib.v3_sim_create(Vec(60, 300, 180), 0, 0, 0, 0, 0, 0, .2, 1, 600)
    steer = Vec(-60, 60, 0)
    assert ctx and lib.v3_sim_arm_and_seed(ctx, 0, steer)
    log = []
    raw, rpm = Currents(), Vec()
    for ms in range(146):
        sent = ms - delay
        if sent in (0, 20, 40):
            data = (F * 36)()
            for i in range(3):
                data[12 * i] = 20000
                data[12 * i + 2] = 0.1 + (sent + 20 * i) / 1000
                data[12 * i + 3] = 1
            assert lib.v3_sim_push_chunk(ctx, ms * 1000, sent // 20 + 1, sent * 1000 + 40500, data, 3)
        ok = lib.v3_sim_step_1ms(ctx, ms * 1000, 0, 0, 0, 0, 0, 0, steer, Vec(), Vec(), raw, rpm)
        assert bool(ok) == (ms < 145)
        log.append((tuple(raw), tuple(rpm)))
    lib.v3_sim_destroy(ctx)
    return log


assert delayed_stream(7) == delayed_stream(20)

lib.v3_sim_configure_feedback.argtypes = [P, ct.c_uint, ct.c_uint]
for horizon in (0, 20, 40):
    ctx = lib.v3_sim_create(Vec(60, 300, 180), 0, 0, 0, 0, 0, 0, .2, 2, 600)
    assert ctx
    assert not lib.v3_sim_configure_feedback(ctx, 10, 0)
    assert not lib.v3_sim_configure_feedback(ctx, horizon, 30)
    assert lib.v3_sim_configure_feedback(ctx, horizon, 10)
    assert lib.v3_sim_arm_and_seed(ctx, 0, Vec(-60, 60, 0))
    assert not lib.v3_sim_configure_feedback(ctx, 0, 0)
    lib.v3_sim_destroy(ctx)
