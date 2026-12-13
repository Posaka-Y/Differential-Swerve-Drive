// Shared by the offline review and Node. Coordinates are map metres, headings in degrees.
'use strict';
const MapRoute = (() => {
  const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  const rad = Math.PI / 180;
  const defaults = {
    radius: 0.4,
    margin: 0.05,
    speed: 0.45,
    acceleration: 0.6,
    lateral: 0.6,
    yawRate: 1.5,
    motorRpm: 60,
    obstacles: [],
  };

  // Minimum of parabolas f[j] + (i-j)^2. The virtual outer border is blocked.
  function edt(cells, w, h) {
    const d = new Float64Array(w * h);
    const n = Math.max(w, h) + 2;
    const sites = new Int32Array(n),
      cuts = new Float64Array(n),
      f = new Float64Array(n);
    function pass(base, stride, count) {
      f[0] = f[count + 1] = 0;
      for (let i = 1; i <= count; i++) f[i] = d[base + (i - 1) * stride];
      let k = 0;
      sites[0] = 0;
      cuts[0] = -Infinity;
      for (let i = 1; i <= count + 1; i++) {
        let cut;
        while (true) {
          const j = sites[k];
          cut = (f[i] - f[j] + i * i - j * j) / (2 * (i - j));
          if (cut > cuts[k]) break;
          k--;
        }
        sites[++k] = i;
        cuts[k] = cut;
      }
      cuts[k + 1] = Infinity;
      k = 0;
      for (let i = 1; i <= count; i++) {
        while (cuts[k + 1] < i) k++;
        d[base + (i - 1) * stride] = f[sites[k]] + (i - sites[k]) ** 2;
      }
    }
    for (let i = 0; i < d.length; i++) d[i] = cells[i] === 2 ? w * w + h * h : 0;
    for (let y = 0; y < h; y++) pass(y * w, 1, w);
    for (let x = 0; x < w; x++) pass(x, w, h);
    return d;
  }

  function grid(map) {
    const {
      width: w,
      height: h,
      resolution: r,
      origin: [ox, oy, yaw],
    } = map;
    if (
      ![w, h].every(Number.isSafeInteger) ||
      w < 1 ||
      h < 1 ||
      w * h > 16e6 ||
      ![r, ox, oy, yaw].every(Number.isFinite) ||
      r <= 0
    )
      throw Error('地図の形式を確認してください');
    const cells = new Uint8Array(w * h);
    let i = 0;
    for (const [value, count] of map.runs) {
      if (
        ![0, 1, 2].includes(value) ||
        !Number.isSafeInteger(count) ||
        count < 1 ||
        i + count > cells.length
      )
        throw Error('地図データが不正です');
      cells.fill(value, i, i + count);
      i += count;
    }
    if (i !== cells.length) throw Error('地図データが不足しています');
    const d = edt(cells, w, h);
    // Distance to the nearest blocked cell centre minus its half diagonal.
    for (i = 0; i < d.length; i++) d[i] = (Math.sqrt(d[i]) - Math.SQRT1_2) * r;
    const c = Math.cos(yaw),
      s = Math.sin(yaw);
    const local = ([x, y]) => [((x - ox) * c + (y - oy) * s) / r, ((y - oy) * c - (x - ox) * s) / r];
    const world = ([u, v]) => [ox + r * (u * c - v * s), oy + r * (u * s + v * c)];
    const center = (i) => [(i % w) + 0.5, Math.floor(i / w) + 0.5];
    const index = ([u, v]) =>
      u >= 0 && v >= 0 && u < w && v < h ? Math.floor(v) * w + Math.floor(u) : -1;
    return { w, h, r, cells, d, local, world, center, index, sha256: map.sha256 };
  }

  // Work in fractional cell coordinates. All returned distances are metres.
  function field(g, obstacles) {
    const { r, index, center } = g;
    const d = g.d.slice();
    for (const [x, y, radius] of obstacles) {
      const [u, v] = g.local([x, y]);
      for (let i = 0; i < d.length; i++) {
        if (d[i] <= 0) continue;
        const dx = (i % g.w) + 0.5 - u,
          dy = Math.floor(i / g.w) + 0.5 - v;
        d[i] = Math.min(d[i], Math.sqrt(dx * dx + dy * dy) * r - radius);
      }
    }
    function clearance(p) {
      const i = index(p);
      return i < 0 ? -Infinity : d[i] - distance(p, center(i)) * r;
    }
    function segment(a, b) {
      const len = distance(a, b),
        n = Math.max(1, Math.ceil(len * 2));
      // A sample certifies a neighbourhood by the 1-Lipschitz property of
      // distance. Use the stronger of the end-point and dense certificates.
      const ends = Math.min(clearance(a), clearance(b));
      let min = ends;
      for (let j = 1; j < n; j++) min = Math.min(min, clearance(mix(a, b, j / n)));
      return Math.max(ends - (len * r) / 2, min - (len * r) / (2 * n));
    }
    return { d, clearance, segment };
  }

  class Queue {
    items = [];
    push(item) {
      let i = this.items.length;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (this.items[p][0] <= item[0]) break;
        this.items[i] = this.items[p];
        i = p;
      }
      this.items[i] = item;
    }
    pop() {
      const a = this.items,
        first = a[0],
        last = a.pop();
      if (!a.length) return first;
      let i = 0;
      while (2 * i + 1 < a.length) {
        let j = 2 * i + 1;
        if (j + 1 < a.length && a[j + 1][0] < a[j][0]) j++;
        if (a[j][0] >= last[0]) break;
        a[i] = a[j];
        i = j;
      }
      a[i] = last;
      return first;
    }
  }

  function search(g, f, a, b, required, penalty = null) {
    const { w, h, r, center, index } = g;
    const start = index(a),
      end = index(b);
    const cost = new Float64Array(w * h).fill(Infinity),
      prev = new Int32Array(w * h);
    const q = new Queue(),
      target = center(end);
    cost[start] = 0;
    q.push([0, start, 0]);
    while (q.items.length) {
      const [, i, spent] = q.pop();
      if (cost[i] !== spent) continue;
      if (i === end) {
        const path = [b];
        for (let j = i; j !== start; j = prev[j]) path.push(center(j));
        path.push(center(start), a);
        return path.reverse();
      }
      const x = i % w,
        y = Math.floor(i / w);
      for (let dy = -1; dy <= 1; dy++)
        for (let dx = -1; dx <= 1; dx++) {
          if (x + dx < 0 || x + dx >= w || y + dy < 0 || y + dy >= h) continue;
          const j = i + dy * w + dx,
            step = dx && dy ? Math.SQRT2 : 1;
          const next = spent + step * (penalty ? 1 + penalty[j] : 1);
          if (next >= cost[j] || Math.min(f.d[i], f.d[j]) < required + (step * r) / 2) continue;
          if (dx && dy && Math.min(f.d[i + dx], f.d[i + dy * w]) < required) continue;
          cost[j] = next;
          prev[j] = i;
          q.push([next + distance(center(j), target), j, next]);
        }
    }
    return null;
  }

  // A second search discourages the first corridor without making it impassable.
  // This lets the time model compare passing on different sides of an obstacle.
  function corridorPenalty(g, path, width) {
    const seed = new Uint8Array(g.w * g.h).fill(2);
    for (const point of path) seed[g.index(point)] = 0;
    // The exterior border also repels this alternative from the map edge.
    const d = edt(seed, g.w, g.h);
    const cost = new Float32Array(seed.length);
    for (let i = 0; i < cost.length; i++) cost[i] = Math.max(0, 1 - (Math.sqrt(d[i]) * g.r) / width);
    return cost;
  }

  function simplify(path, f, required) {
    const result = [path[0]];
    for (let i = 0; i < path.length - 1;) {
      let j = path.length - 1;
      while (j > i + 1 && f.segment(path[i], path[j]) < required) j--;
      if (distance(path[i], path[j]) > 1e-9) result.push(path[j]);
      i = j;
    }
    return result;
  }

  // Flatten quadratic fillets, then certify every actual playback chord.
  function round(path, f, r, required, blend) {
    const points = [path[0]];
    for (let i = 1; i < path.length - 1; i++) {
      const a = path[i - 1],
        b = path[i],
        c = path[i + 1];
      const ab = distance(a, b),
        bc = distance(b, c);
      let accepted = false;
      for (let trim = Math.min(ab, bc) * blend; trim > 0.5; trim *= 0.5) {
        const left = mix(b, a, trim / ab),
          right = mix(b, c, trim / bc);
        const arc = [left],
          n = Math.max(4, Math.ceil((2 * trim * r) / 0.015));
        for (let j = 1; j <= n; j++) {
          const t = j / n;
          arc.push(mix(mix(left, b, t), mix(b, right, t), t));
        }
        if (arc.every((p, j) => !j || f.segment(arc[j - 1], p) >= required)) {
          points.push(...arc);
          accepted = true;
          break;
        }
      }
      if (!accepted) points.push(b);
    }
    if (path.length > 1) points.push(path.at(-1));
    return points;
  }

  // CAD pivots, tread and gear ratios from isaac_sim/diamond_planner.py and drive.py.
  const pivots = [
    [-0.23380231, -0.13498597],
    [0.23380261, -0.13498547],
    [0.00000064, 0.2699715],
  ];
  const steerRatio = 40 / 55,
    driveRatio = 4 * steerRatio,
    tread = 0.034;
  function wheelVectors(dx, dy, yaw, k) {
    const c = Math.cos(yaw),
      s = Math.sin(yaw);
    return pivots.map(([x, y]) => [c * dx + s * dy - k * y, -s * dx + c * dy + k * x]);
  }

  function profile(path, options) {
    const points = [path[0]];
    for (let i = 1; i < path.length; i++) {
      const len = distance(path[i - 1], path[i]);
      if (len < 1e-12) continue;
      const n = Math.max(path.length === 2 ? 2 : 1, Math.ceil(len / 0.012));
      for (let j = 1; j <= n; j++) points.push(mix(path[i - 1], path[i], j / n));
    }
    return timeProfile(points, options);
  }

  // The comparison passes exactly the same collision-checked vertices to every stage.
  function timeProfile(points, options) {
    const { start, goal, speed, acceleration, lateral, yawRate, motorRpm } = options;
    const delta = (((((goal[2] - start[2]) % 360) + 540) % 360) - 180) * rad;
    const spin = points.length === 1;
    if (spin && !delta) return { distance_m: 0, time_s: 0, samples: [[0, ...start, 0]] };
    if (spin) {
      const steps = Math.max(2, Math.ceil(Math.abs(delta) / 0.04));
      for (let i = 0; i < steps; i++) points.push(points[0]);
    }
    const last = points.length - 1;
    const ds = points
      .slice(1)
      .map((p, i) => (spin ? (0.27 * Math.abs(delta)) / last : distance(points[i], p)));
    const total = ds.reduce((a, b) => a + b, 0),
      k = delta / total;
    const accel = Math.min(acceleration, 3 / Math.max(Math.abs(k), 1e-12));
    const v = new Float64Array(last + 1).fill(Math.min(speed, yawRate / Math.max(Math.abs(k), 1e-12)));
    const demand = new Float64Array(last);
    const yaw = [start[2] * rad];
    let previous;
    for (let i = 0; i < last; i++) {
      const dx = (points[i + 1][0] - points[i][0]) / ds[i],
        dy = (points[i + 1][1] - points[i][1]) / ds[i];
      yaw.push(yaw[i] + k * ds[i]);
      const wheels = wheelVectors(dx, dy, (yaw[i] + yaw[i + 1]) / 2, k);
      const step = i ? (ds[i] + ds[i - 1]) / 2 : ds[i];
      if (i) {
        const curvature = Math.hypot(dx - previous.dx, dy - previous.dy) / step;
        v[i] = Math.min(v[i], Math.sqrt(lateral / Math.max(curvature, 1e-12)));
      }
      wheels.forEach(([x, y], j) => {
        const [u, w] = i ? previous.wheels[j] : [x, y];
        const steer = Math.atan2(Math.abs(x * w - y * u), Math.abs(x * u + y * w)) / step;
        const rpm = ((Math.hypot(x, y) / (tread * driveRatio) + steer / steerRatio) * 30) / Math.PI;
        demand[i] = Math.max(demand[i], rpm);
        const cap = motorRpm / Math.max(rpm, 1e-12);
        v[i] = Math.min(v[i], cap);
        v[i + 1] = Math.min(v[i + 1], cap);
      });
      previous = { dx, dy, wheels };
    }
    v[0] = v[last] = 0;
    for (let i = 0; i < last; i++)
      v[i + 1] = Math.min(v[i + 1], Math.sqrt(v[i] ** 2 + 2 * accel * ds[i]));
    for (let i = last - 1; i >= 0; i--)
      v[i] = Math.min(v[i], Math.sqrt(v[i + 1] ** 2 + 2 * accel * ds[i]));
    let peakRpm = 0;
    for (let i = 0; i < last; i++) {
      peakRpm = Math.max(peakRpm, demand[i] * Math.max(v[i], v[i + 1]));
    }
    let time = 0;
    const samples = points.map(([x, y], i) => {
      if (i) time += (2 * ds[i - 1]) / (v[i] + v[i - 1]);
      return [time, x, y, yaw[i] / rad, spin ? 0 : v[i]];
    });
    return {
      distance_m: spin ? 0 : total,
      time_s: time,
      peak_motor_rpm: peakRpm,
      samples,
      ...(spin ? { spinRates: Array.from(v, (x) => x * k) } : {}),
    };
  }

  function plan(g, params) {
    const options = { ...defaults, ...params };
    const { start, goal, radius, margin, speed, acceleration, lateral, yawRate, motorRpm, obstacles } =
      options;
    const triple = (p) => Array.isArray(p) && p.length === 3 && p.every(Number.isFinite);
    if (
      !triple(start) ||
      !triple(goal) ||
      !Array.isArray(obstacles) ||
      !obstacles.every((p) => triple(p) && p[2] > 0) ||
      !Number.isFinite(margin) ||
      margin < 0 ||
      ![radius, speed, acceleration, lateral, yawRate, motorRpm].every(
        (x) => Number.isFinite(x) && x > 0,
      )
    )
      throw Error('座標・方位・走行条件を確認してください');
    const a = g.local(start),
      b = g.local(goal),
      required = radius + margin;
    if (!Number.isFinite(required) || !Number.isFinite(goal[2] - start[2]))
      throw Error('入力範囲を確認してください');
    const f = field(g, obstacles);
    if (f.clearance(a) < required) throw Error('始点の空きが不足しています');
    if (f.clearance(b) < required) throw Error('目標の空きが不足しています');
    const candidates = [];
    function evaluate(points) {
      let min = f.clearance(points[0]);
      for (let j = 1; j < points.length; j++) min = Math.min(min, f.segment(points[j - 1], points[j]));
      if (min < required) return;
      const result = profile(points.map(g.world), options);
      if (!Number.isFinite(result.time_s)) return;
      if (!candidates.some((c) => c.time_s === result.time_s && c.distance_m === result.distance_m))
        candidates.push({ ...result, margin_m: min - radius });
    }
    if (f.segment(a, b) >= required) evaluate([a, b]);
    else {
      for (const extra of [0, 0.04, 0.1]) {
        const limit = required + extra;
        if (Math.min(f.clearance(a), f.clearance(b)) < limit) continue;
        const raw = search(g, f, a, b, limit);
        if (!raw) break;
        const paths = [raw];
        if (extra === 0) {
          const penalty = corridorPenalty(g, raw, required);
          const alternate = search(g, f, a, b, limit, penalty);
          if (alternate) paths.push(alternate);
        }
        for (const path of paths) {
          const simple = simplify(path, f, limit);
          for (const blend of [0.48, 0.25, 0]) evaluate(round(simple, f, g.r, required, blend));
        }
      }
    }
    if (!candidates.length) throw Error('通過できる経路が見つかりません');
    candidates.sort((a, b) => a.time_s - b.time_s || b.margin_m - a.margin_m);
    return {
      schema: 'map-route-review-v1',
      map_sha256: g.sha256,
      options,
      columns: ['time_s', 'x_m', 'y_m', 'yaw_deg', 'speed_mps'],
      candidate_count: candidates.length,
      alternatives: candidates.map(({ time_s, distance_m, margin_m }) => ({
        time_s,
        distance_m,
        margin_m,
      })),
      ...candidates[0],
    };
  }

  // Alternate one change at a time. Do not change search, clearance or acceleration.
  function speedStages(base) {
    if (!base.distance_m) return [base];
    const points = base.samples.map((row) => row.slice(1, 3));
    const stages = [base];
    for (let i = 1; i <= 10; i++) {
      const options = {
        ...base.options,
        speed: base.options.speed + 0.15 * Math.ceil(i / 2),
        motorRpm: base.options.motorRpm + 20 * Math.floor(i / 2),
      };
      const profile = timeProfile(points, options);
      stages.push({
        schema: base.schema,
        map_sha256: base.map_sha256,
        columns: base.columns,
        options,
        margin_m: base.margin_m,
        fixed_path: {
          stage: i,
          base_speed_mps: base.options.speed,
          base_motor_rpm: base.options.motorRpm,
        },
        ...profile,
      });
    }
    return stages;
  }

  function speedSummary(stages) {
    return stages.map((stage, i) => ({
      stage: i,
      speed_limit_mps: stage.options.speed,
      rpm_limit: stage.options.motorRpm,
      peak_speed_mps: stage.samples.reduce((peak, row) => Math.max(peak, row[4]), 0),
      peak_motor_rpm: stage.peak_motor_rpm ?? 0,
      time_s: stage.time_s,
      saved_s: i ? stages[i - 1].time_s - stage.time_s : 0,
    }));
  }

  function poseAt(result, time) {
    const a = result.samples;
    if (time <= 0) return a[0];
    if (time >= result.time_s) return a.at(-1);
    let lo = 0,
      hi = a.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (a[mid][0] <= time) lo = mid;
      else hi = mid;
    }
    const p = a[lo],
      q = a[hi],
      t = (time - p[0]) / (q[0] - p[0]);
    // For pure rotations use the same constant-acceleration interpolation.
    let u = t;
    if (p[4] + q[4]) u = (t * (2 * p[4] + t * (q[4] - p[4]))) / (p[4] + q[4]);
    else if (result.spinRates) {
      const v = result.spinRates[lo],
        w = result.spinRates[hi];
      u = (t * (2 * v + t * (w - v))) / (v + w);
    }
    return [time, ...[1, 2, 3, 4].map((i) => p[i] + (q[i] - p[i]) * (i === 4 ? t : u))];
  }
  return { grid, plan, poseAt, speedStages, speedSummary, defaults, pivots };
})();
if (typeof module !== 'undefined') module.exports = MapRoute;
