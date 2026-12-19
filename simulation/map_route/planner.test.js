'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { grid, plan, poseAt } = require('./planner.js');

function room(occupancy = () => 2, origin = [0, 0, 0], w = 100, h = 80, r = 0.05) {
  const runs = [];
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const v = occupancy(x, y);
      if (runs.at(-1)?.[0] === v) runs.at(-1)[1]++;
      else runs.push([v, 1]);
    }
  return grid({ width: w, height: h, resolution: r, origin, runs });
}
const route = { start: [1, 2, 0], goal: [4, 2, 0] };
const near = (a, b, eps = 1e-8) => assert.ok(Math.abs(a - b) < eps, a + ' != ' + b);

test('straight path keeps exact endpoints and time interpolation', () => {
  const result = plan(room(), route);
  near(result.distance_m, 3);
  near(poseAt(result, result.time_s / 2)[1], 2.5);
  assert.equal(result.samples[0][4], 0);
  assert.equal(result.samples.at(-1)[4], 0);
  assert.equal(result.candidate_count, 1);
});

test('rotate in place across wrap, stationary goal and subcell translation', () => {
  const g = room();
  const spin = plan(g, { start: [2, 2, 170], goal: [2, 2, -170] });
  near(spin.distance_m, 0);
  near(spin.samples.at(-1)[3], 190);
  near(poseAt(spin, spin.time_s / 2)[3], 180);
  const stop = plan(g, { start: [2, 2, 0], goal: [2, 2, 360] });
  near(stop.time_s, 0);
  assert.ok(plan(g, { start: [2, 2, 0], goal: [2.0001, 2, 0] }).time_s > 0);
});

test('world transform honors arbitrary origin yaw', () => {
  const g = room(() => 2, [-1.2, 2, 0.7]);
  const s = g.world([20, 40]),
    t = g.world([80, 40]);
  const result = plan(g, { start: [...s, 10], goal: [...t, 120] });
  near(result.distance_m, 3);
  near(result.samples.at(-1)[3], 120);
  near(g.local(t)[0], 80);
});

test('occupied and unknown barriers both block, no diagonal leaks', () => {
  for (const state of [0, 1]) {
    assert.throws(
      () =>
        plan(
          room((x) => (x === 50 ? state : 2)),
          route,
        ),
      /経路/,
    );
    assert.throws(
      () =>
        plan(
          room((x, y) => (x === 50 && y !== 40 ? state : 2)),
          route,
        ),
      /経路/,
    );
  }
  const g = room((x, y) => (x === y ? 0 : 2));
  assert.throws(() => plan(g, { start: [1, 3, 0], goal: [3, 1, 0], radius: 0.005, margin: 0 }), /経路/);
});

test('exact bounds of distance transform include the exterior', () => {
  const g = room((x, y) => (x === 9 && y === 14 ? 1 : 2), [0, 0, 0], 21, 23, 0.1);
  g.d.forEach((d, i) => {
    const x = i % g.w,
      y = Math.floor(i / g.w);
    near(d, 0.1 * (Math.min(x + 1, y + 1, g.w - x, g.h - y, Math.hypot(x - 9, y - 14)) - Math.SQRT1_2));
  });
});

test('invalid inputs and insufficient clearance do not return a stale path', () => {
  const g = room();
  for (const params of [
    { start: [0, 2, 0] },
    { goal: [6, 1, 0] },
    { margin: -1 },
    { speed: 0 },
    { motorRpm: 0 },
    { radius: NaN },
    { goal: [2, 3, Infinity] },
    { obstacles: [[1, 1, -1]] },
    { obstacles: [[1, 2, 0.3]] },
  ])
    assert.throws(() => plan(g, { ...route, ...params }));
  assert.throws(() =>
    grid({ width: 10, height: 10, origin: [0, 0, 0], resolution: 1, runs: [[2, 99]] }),
  );
});

test('added obstacles trigger independent replans and time selection', () => {
  const g = room(),
    obstacles = [[2.5, 2, 0.25]];
  const result = plan(g, { ...route, obstacles });
  assert.ok(result.distance_m > 3);
  assert.equal(result.time_s, Math.min(...result.alternatives.map((c) => c.time_s)));
  for (let t = 0; t < result.time_s; t += 0.005) {
    const [, x, y] = poseAt(result, t);
    assert.ok(Math.hypot(x - 2.5, y - 2) >= 0.25 + 0.4 + result.margin_m - 1e-9);
  }
  near(plan(g, route).distance_m, 3);
  const slow = plan(g, { ...route, obstacles, motorRpm: 20 });
  assert.ok(slow.time_s > result.time_s);
});

test('speed, yaw rate, acceleration and braking limits on a detour', () => {
  const options = {
    ...route,
    goal: [4, 2, 155],
    obstacles: [[2.45, 2, 0.3]],
    speed: 0.32,
    yawRate: 0.15,
    acceleration: 0.27,
  };
  const { samples } = plan(room(), options);
  for (let i = 1; i < samples.length; i++) {
    const [t, x, y, h, v] = samples[i],
      [t0, x0, y0, h0, v0] = samples[i - 1];
    assert.ok(t > t0 && v <= options.speed);
    near(((t - t0) * (v0 + v)) / 2, Math.hypot(x - x0, y - y0));
    assert.ok(Math.abs(v - v0) / (t - t0) <= options.acceleration + 1e-9);
    assert.ok((Math.abs(h - h0) * Math.PI) / 180 / (t - t0) <= options.yawRate + 1e-9);
  }
});

test('fixed map detour respects blocked cell extents after smoothing', () => {
  const g = room((x, y) => (x >= 40 && x < 60 && y >= 30 && y < 50 ? 0 : 2));
  const result = plan(g, route);
  for (let t = 0; t < result.time_s; t += 0.002) {
    const [, x, y] = poseAt(result, t);
    const d = Math.hypot(Math.max(2 - x, x - 3, 0), Math.max(1.5 - y, y - 2.5, 0));
    assert.ok(d >= 0.4 + result.margin_m - 1e-9);
  }
});

test('speed stages keep the certified path, heading and clearance fixed', () => {
  const { speedStages, speedSummary } = require('./planner.js');
  const result = plan(room(), { ...route, goal: [4, 2, 95], obstacles: [[2.45, 2, 0.3]] });
  const stages = speedStages(result);
  const rows = speedSummary(stages);
  assert.equal(stages.length, 11);
  assert.equal(stages[0], result);
  const geometry = (p) => p.samples.map((row) => row.slice(1, 4));
  for (const [i, row] of rows.entries()) {
    const item = stages[i];
    assert.deepEqual(geometry(item), geometry(result));
    assert.equal(item.margin_m, result.margin_m);
    assert.equal(item.options.acceleration, result.options.acceleration);
    assert.equal(item.options.lateral, result.options.lateral);
    assert.ok(row.saved_s >= -1e-10);
    assert.ok(row.peak_motor_rpm <= row.rpm_limit + 1e-9);
    assert.ok(row.peak_speed_mps <= row.speed_limit_mps + 1e-9);
    near(item.samples.at(-1)[4], 0);
    if (i) {
      near(row.speed_limit_mps - rows[i - 1].speed_limit_mps, i % 2 ? 0.15 : 0);
      near(row.rpm_limit - rows[i - 1].rpm_limit, i % 2 ? 0 : 20);
    }
  }
});
test('no translation means no translational speed sweep', () => {
  const { speedStages } = require('./planner.js');
  for (const yaw of [0, 90])
    assert.equal(speedStages(plan(room(), { ...route, goal: [1, 2, yaw] })).length, 1);
});

test('wheel peak target uses the grounded 34 mm radius, not motor shaft rpm', () => {
  const metresPerSecondPerRpm = (2 * Math.PI * 0.034) / 60;
  const acceleration = 1.5;
  const reverse = (length, wheelRpm) => {
    const g = room(() => 2, [-length - 1, -1, 0], Math.ceil((length + 2) * 50), 100, 0.02);
    const speed = wheelRpm * metresPerSecondPerRpm;
    return plan(g, { start: [0, 0, 0], goal: [-length, 0, 0], speed, acceleration, motorRpm: 422.1 });
  };
  for (const rpm of [300, 600, 900]) {
    const result = reverse(18, rpm);
    const peakSpeed = Math.max(...result.samples.map((row) => row[4]));
    near(peakSpeed / metresPerSecondPerRpm, rpm);
    near(result.peak_motor_rpm, rpm / ((4 * 40) / 55));
    near(result.samples.at(-1)[4], 0);
  }
  // Only the midpoint reaches the target. A cruise plateau is optional.
  const brief = reverse(6.854, 900);
  const wheelRpm = brief.samples.map((row) => row[4] / metresPerSecondPerRpm);
  near(Math.max(...wheelRpm), 900);
  assert.equal(wheelRpm.filter((rpm) => rpm >= 900 - 1e-9).length, 1);
  near(brief.samples.at(-1)[4], 0);
  const short = reverse(6, 900);
  const peak = Math.max(...short.samples.map((row) => row[4]));
  near(peak, Math.sqrt(6 * acceleration));
  assert.ok(peak / metresPerSecondPerRpm < 855);
});
