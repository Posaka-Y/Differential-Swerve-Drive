'use strict';
const $ = (id) => document.getElementById(id);
let scenario, g;
const canvas = $('map'),
  ctx = canvas.getContext('2d');
const bg = document.createElement('canvas');
function loadMap() {
  scenario = $('source').selectedIndex ? saved.competition : saved;
  g = MapRoute.grid(scenario.map);
  const scale = Math.min(3, 3000 / Math.max(g.w, g.h));
  canvas.width = Math.round(g.w * scale);
  canvas.height = Math.round(g.h * scale);

  bg.width = g.w;
  bg.height = g.h;
  const context = bg.getContext('2d'),
    pixels = context.createImageData(g.w, g.h);
  const palette = [
    [244, 247, 250, 255],
    [89, 101, 121, 255],
    [29, 46, 68, 255],
  ];
  g.cells.forEach((v, i) => pixels.data.set(palette[v], 4 * i));
  context.putImageData(pixels, 0, 0);
  $('scale').textContent = (g.r * 1000).toFixed(1) + ' mm / 格子';
  reset();
}
$('source').hidden = !saved.competition;
$('source').onchange = loadMap;
const poseNames = ['start', 'goal'],
  fields = ['radius', 'margin', 'speed', 'motorRpm'];
for (const [i, id] of poseNames.entries()) {
  const title = document.createElement('h3');
  title.textContent = i ? '目標姿勢（B）' : '開始姿勢（A）';
  const block = document.createElement('div');
  block.className = 'triple';
  ['X [m]', 'Y [m]', '方位 [deg]'].forEach((name, j) => {
    const label = document.createElement('label'),
      input = document.createElement('input');
    label.textContent = name;
    input.id = id + j;
    input.type = 'number';
    input.step = j === 2 ? '1' : '0.01';
    input.setAttribute('aria-label', title.textContent + ' ' + name);
    label.append(input);
    block.append(label);
  });
  $('poses').append(title, block);
}

let lastSettings,
  mode,
  obstacles,
  result,
  time = 0,
  frame = null,
  lastTick;
const historyStack = [];
function selectMode(value) {
  mode = value;
  document
    .querySelectorAll('[data-mode]')
    .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
}
document.querySelectorAll('[data-mode]').forEach((b) => (b.onclick = () => selectMode(b.dataset.mode)));
function read() {
  const options = { obstacles: obstacles.map((p) => p.slice()) };
  for (const id of poseNames) options[id] = [0, 1, 2].map((j) => $(id + j).valueAsNumber);
  for (const id of fields) options[id] = $(id).valueAsNumber;
  return options;
}
function write(options) {
  obstacles = options.obstacles.map((p) => p.slice());
  for (const id of poseNames)
    options[id].forEach((v, j) => ($(id + j).value = Number.isFinite(v) ? v : ''));
  for (const id of fields) $(id).value = Number.isFinite(options[id]) ? options[id] : '';
  update();
}
function reset() {
  historyStack.length = 0;
  selectMode('goal');
  $('size').value = '0.15';
  write({ ...MapRoute.defaults, ...scenario });
}
$('reset').onclick = reset;
$('undo').onclick = () => {
  if (historyStack.length) write(historyStack.pop());
};
function remember() {
  historyStack.push(read());
  if (historyStack.length > 100) historyStack.shift();
}
for (const input of document.querySelectorAll('input[type=number]')) {
  if (input.id === 'size') continue;
  input.oninput = () => {
    historyStack.push(lastSettings);
    if (historyStack.length > 100) historyStack.shift();
    update();
  };
}
function fit() {
  const rect = canvas.getBoundingClientRect(),
    z = Math.min(rect.width / g.w, rect.height / g.h);
  return { z, x: rect.x + (rect.width - g.w * z) / 2, y: rect.y + (rect.height - g.h * z) / 2 };
}
canvas.onclick = (e) => {
  const { z, x, y } = fit();
  const local = [(e.clientX - x) / z, g.h - (e.clientY - y) / z];
  if (g.index(local) < 0) return;
  const p = g.world(local).map((v) => Math.round(v * 1000) / 1000);
  const hit = obstacles.findIndex(([x, y, r]) => Math.hypot(x - p[0], y - p[1]) <= r);
  if (hit < 0 && mode === 'obstacle' && (!$('size').value || !$('size').reportValidity())) return;
  remember();
  if (hit >= 0) obstacles.splice(hit, 1);
  else if (mode === 'obstacle') obstacles.push([...p, $('size').valueAsNumber]);
  else p.forEach((v, j) => ($(mode + j).value = v));
  update();
};

function draw() {
  const { w, h, r, local } = g;
  const unit = w / 850;
  ctx.setTransform(canvas.width / w, 0, 0, -canvas.height / h, 0, canvas.height);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(bg, 0, 0);
  ctx.beginPath();
  const tick = 10 ** Math.floor(Math.log10((w * r) / 10));
  const interval = [1, 2, 5, 10].map((n) => n * tick).find((n) => n >= (w * r) / 20) / r;
  for (let x = 0; x < w; x += interval) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
  }
  for (let y = 0; y < h; y += interval) {
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
  }
  ctx.lineWidth = unit;
  ctx.strokeStyle = '#d6f3ff25';
  ctx.stroke();
  function circle(x, y, radius, fill, stroke) {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1.6 * unit;
      ctx.stroke();
    }
  }
  function text(x, y, label, color, size) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(1, -1);
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold ' + size * unit + 'px system-ui';
    ctx.fillText(label, 0, 0);
    ctx.restore();
  }
  for (const p of obstacles) circle(...local(p), p[2] / r, '#ff9143', '#ffcb91');
  if (result) {
    ctx.beginPath();
    result.samples.forEach(([, x, y]) => ctx.lineTo(...local([x, y])));
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (const [width, color] of [
      [(2 * result.options.radius) / r, '#63ecc34a'],
      [6 * unit, '#08b185'],
      [2.5 * unit, '#adffe1'],
    ]) {
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.stroke();
    }
    const [, x, y, angle] = MapRoute.poseAt(result, time);
    const [u, v] = local([x, y]);
    ctx.save();
    ctx.translate(u, v);
    ctx.rotate((angle * Math.PI) / 180 - scenario.map.origin[2]);
    const R = result.options.radius / r;
    circle(0, 0, R, '#407a82bd', 'white');
    ctx.setLineDash([4 * unit, 4 * unit]);
    circle(0, 0, R + result.options.margin / r, 'transparent', '#fffc');
    ctx.setLineDash([]);
    for (const [px, py] of MapRoute.pivots) circle(px / r, py / r, 4 * unit, '#203c4d', 'white');
    ctx.beginPath();
    ctx.moveTo(R * 0.97, 0);
    ctx.lineTo(R * 0.63, R * 0.17);
    ctx.lineTo(R * 0.63, -R * 0.17);
    ctx.fillStyle = 'white';
    ctx.fill();
    ctx.restore();
  }
  const settings = lastSettings;
  poseNames.forEach((id, i) => {
    const [x, y] = local(settings[id]);
    if (!Number.isFinite(x + y)) return;
    circle(x, y, 14 * unit, i ? '#a1fb76' : '#56edc1', '#16394a');
    text(x, y, i ? 'B' : 'A', '#12353b', 16);
  });
  const bar = interval * 2;
  // Keep the scale off the robot in the lower-left corner of the competition map.
  ctx.save();
  if (scenario === saved.competition) ctx.translate(w - bar - 46 * unit, 0);
  ctx.strokeStyle = 'white';
  ctx.lineWidth = 1.8 * unit;
  ctx.beginPath();
  ctx.moveTo(23 * unit, 27 * unit);
  ctx.lineTo(23 * unit, 20 * unit);
  ctx.lineTo(23 * unit + bar, 20 * unit);
  ctx.lineTo(23 * unit + bar, 27 * unit);
  ctx.stroke();
  text(23 * unit + bar / 2, 38 * unit, Number((bar * r).toPrecision(3)) + ' m', 'white', 14);
  ctx.restore();
  $('clock').textContent = result ? time.toFixed(1) + ' / ' + result.time_s.toFixed(1) + ' s' : '—';
  $('seek').value = time;
  $('resumeHere').disabled = !result || time <= 0;
}
function pause() {
  if (frame !== null) cancelAnimationFrame(frame);
  frame = null;
  $('play').textContent = '▶';
  $('play').setAttribute('aria-label', '再生');
}
function tick(now) {
  time = Math.min(result.time_s, time + ((now - lastTick) * parseFloat($('rate').value)) / 1000);
  lastTick = now;
  draw();
  if (time >= result.time_s) pause();
  else frame = requestAnimationFrame(tick);
}
$('play').onclick = () => {
  if (frame !== null) {
    pause();
    return;
  }
  if (time >= result.time_s) time = 0;
  lastTick = performance.now();
  $('play').textContent = 'Ⅱ';
  $('play').setAttribute('aria-label', '一時停止');
  frame = requestAnimationFrame(tick);
};
$('seek').oninput = () => {
  pause();
  time = $('seek').valueAsNumber;
  draw();
};
$('resumeHere').onclick = () => {
  const [, x, y, yaw] = MapRoute.poseAt(result, time);
  remember();
  write({ ...read(), start: [x, y, yaw] });
};
$('save').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(result)], { type: 'application/json' }));
  link.download = 'map-route-review.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
let stages = [];
function populateStages(base) {
  stages = base ? MapRoute.speedStages(base) : [];
  $('stage').replaceChildren();
  $('stages').replaceChildren();
  $('stage').disabled = stages.length < 2;
  $('comparison').hidden = stages.length < 2;
  for (const row of MapRoute.speedSummary(stages)) {
    const i = row.stage;
    const label = i ? '段階 ' + i : '基準';
    const speed = row.speed_limit_mps.toFixed(2);
    $('stage').add(new Option(label + ' · ' + speed + ' m/s · ' + row.rpm_limit + ' rpm', i));
    const tr = $('stages').insertRow();
    const button = document.createElement('button');
    button.textContent = i || label;
    button.setAttribute('aria-label', label + 'を選択');
    button.onclick = () => displayStage(i);
    tr.insertCell().append(button);
    for (const value of [
      speed,
      row.rpm_limit,
      row.peak_speed_mps.toFixed(3),
      row.peak_motor_rpm.toFixed(1),
      row.time_s.toFixed(3),
      i ? row.saved_s.toFixed(3) : '—',
    ])
      tr.insertCell().textContent = value;
    const bar = document.createElement('div');
    bar.className = 'bar';
    bar.style.width = (100 * row.time_s) / base.time_s + '%';
    tr.insertCell().append(bar);
  }
}
$('stage').onchange = () => displayStage($('stage').selectedIndex);

function update() {
  pause();
  time = 0;
  result = null;
  $('error').textContent = '';
  lastSettings = read();
  try {
    result = MapRoute.plan(g, lastSettings);
  } catch (e) {
    $('error').textContent = e.message;
  }
  populateStages(result);
  displayStage(0);
}
function displayStage(index) {
  pause();
  time = 0;
  result = stages[index] ?? null;
  $('stage').selectedIndex = index;
  for (const tr of $('stages').rows) {
    const selected = tr.sectionRowIndex === index;
    tr.classList.toggle('active', selected);
    tr.querySelector('button').setAttribute('aria-pressed', String(selected));
  }
  $('length').textContent = result ? result.distance_m.toFixed(3) + ' m' : '—';
  $('duration').textContent = result ? result.time_s.toFixed(2) + ' s' : '—';
  $('clearance').textContent = result ? Math.floor(result.margin_m * 1000) + ' mm' : '—';
  $('info').textContent = result
    ? index
      ? '基準の経路を固定。推定時間は基準から ' +
        (stages[0].time_s - result.time_s).toFixed(2) +
        ' 秒短縮。'
      : result.candidate_count === 1
        ? '通過可能な候補は 1 件です。'
        : result.candidate_count + ' 候補から推定時間が最短の経路を選択'
    : '始点・目標・障害物の配置を確認してください。';
  $('undo').disabled = !historyStack.length;
  $('play').disabled = $('seek').disabled = !result?.time_s;
  $('seek').max = result?.time_s || 1;
  $('save').disabled = !result;
  draw();
}
loadMap();
