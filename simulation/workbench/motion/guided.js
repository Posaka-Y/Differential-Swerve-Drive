const byId = id => document.getElementById(id);
const simulateForm = byId('simulate-form');
const fields = simulateForm.elements;
const simulate = byId('simulate');
const nextRun = byId('next-run');
const newSeries = byId('new-series');
const resume = byId('resume-series');
const status = byId('guided-status');
const hwStatus = byId('hardware-status');
const seriesPanel = byId('series-panel');
const headers = ['step-simulation', 'step-hardware', 'step-analysis'];

const directions = {
  forward: '前', backward: '後', left: '左', right: '右', forward_left: '左前',
  forward_right: '右前', backward_left: '左後', backward_right: '右後',
};
const spins = { left: '左旋回', right: '右旋回' };
const bearings = {
  forward: [1, 0], backward: [-1, 0], left: [0, 1], right: [0, -1],
  forward_left: [Math.SQRT1_2, Math.SQRT1_2], forward_right: [Math.SQRT1_2, -Math.SQRT1_2],
  backward_left: [-Math.SQRT1_2, Math.SQRT1_2], backward_right: [-Math.SQRT1_2, -Math.SQRT1_2],
};
const outcomes = { completed: '完了', stopped: '停止', failed: '失敗', unknown: '結果未確認' };
const phases = { running: '試験中', done: '終了', interrupted: '中断', error: '失敗' };
const fmt = new Intl.NumberFormat('ja-JP', { maximumFractionDigits: 2 });

let url = new URL(location.href);
let id = url.searchParams.get('id');
let editing = url.searchParams.get('new') === '1';
let snapshot;
let reachable = false;
let pending;
let actionMessage = '';
let connectionMessage = '試験状況を確認しています。';
let refreshSerial = 0;
let lastSeries;
let lastSimulation;
let animationFrame;

function setURL() {
  url = new URL(location.href);
  if (id) url.searchParams.set('id', id);
  else url.searchParams.delete('id');
  if (editing) url.searchParams.set('new', '1');
  else url.searchParams.delete('new');
  history.replaceState(null, '', url);
}

function node(tag, text) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  return element;
}

function number(value) {
  return Number.isFinite(value) ? fmt.format(value) : '—';
}

function conditionText(condition) {
  const spin = condition.motion === 'spin';
  const mapSweep = condition.motion === 'map_sweep';
  const distance = condition.mode === 'distance';
  return [
    spin ? 'その場で回る' : mapSweep ? '全周マップ収録' : 'まっすぐ移動',
    (spin ? spins : directions)[condition.direction],
    `車輪 毎分 ${condition.rpm} 回転`,
    distance ? `片道 ${condition.distance_m} m` : mapSweep ? `片道 ${condition.seconds} 秒（前後で各360°旋回）` : `${condition.seconds} 秒`,
  ].filter(Boolean).join(' ／ ');
}

function pickedMotion() {
  const choice = fields.choice.value;
  if (choice === 'roundtrip') return { motion: 'translate', mode: 'distance', direction: 'forward' };
  if (choice === 'map_sweep') return { motion: 'map_sweep', mode: 'timed', direction: 'forward' };
  const spin = choice.startsWith('spin_');
  return { motion: spin ? 'spin' : 'translate', mode: 'timed', direction: spin ? choice.slice(5) : choice };
}

function setFields(condition) {
  if (!condition) return;
  fields.choice.value = condition.mode === 'distance' ? 'roundtrip'
    : condition.motion === 'map_sweep' ? 'map_sweep'
    : condition.motion === 'spin' ? `spin_${condition.direction}` : condition.direction;
  for (const key of ['rpm', 'seconds', 'distance_m']) {
    if (condition[key] != null) fields[key].value = condition[key];
  }
  syncFields();
}

function syncFields() {
  const condition = pickedMotion();
  const distance = condition.mode === 'distance';
  const spin = condition.motion === 'spin';
  const mapSweep = condition.motion === 'map_sweep';
  fields.rpm.min = distance ? 5 : (spin || mapSweep) ? 6 : 0;
  fields.rpm.max = distance ? 200 : (spin || mapSweep) ? 40 : 100;
  byId('guided-seconds').hidden = fields.seconds.disabled = distance;
  byId('guided-distance').hidden = fields.distance_m.disabled = !distance;
  const spinHint = byId('guided-spin-hint');
  spinHint.hidden = !(spin || mapSweep);
  spinHint.textContent = mapSweep
    ? '片道の直進時間です。出発点と折返し点で30 rpmの360°旋回を1回ずつ行います。'
    : '120° の方位上限に達すると先に終了します。';
  byId('condition-settings').querySelector('summary').textContent = distance ? '速さや距離を変更する' : '速さや時間を変更する';
  const interval = distance ? `片道 ${fields.distance_m.value} m` : mapSweep ? `片道 ${fields.seconds.value} 秒` : `${fields.seconds.value} 秒間`;
  byId('guided-condition-summary').textContent = `${fields.choice.selectedOptions[0].text} ／ ${interval} ／ 車輪は毎分 ${fields.rpm.value} 回転`;
}

function updateSimAvailability() {
  simulate.disabled = !reachable || Boolean(pending || snapshot?.busy);
  return snapshot?.busy ? '別の試験が進行中です。終了後に予測できます。' : '';
}

function showProgress(step) {
  for (const [index, key] of headers.entries()) {
    const element = byId(key);
    if (index === step) element.setAttribute('aria-current', 'step');
    else element.removeAttribute('aria-current');
  }
}

function resultMeasures(condition) {
  const spin = condition.motion === 'spin';
  const mapSweep = condition.motion === 'map_sweep';
  const distance = condition.mode === 'distance';
  const [forward, left] = bearings[condition.direction] || bearings.forward;
  return [
    { label: spin ? '前後の移動' : (distance || mapSweep) ? '帰ってきた前後の位置' : '進んだ距離',
      axes: { final_x_mm: spin ? 1 : forward, final_y_mm: spin ? 0 : left }, unit: 'mm',
      kind: (spin || distance || mapSweep) ? 'position' : 'travel', positive: '前', negative: '後ろ' },
    { label: (distance || mapSweep) ? '帰ってきた左右の位置' : '横ずれ',
      axes: { final_x_mm: spin ? 0 : -left, final_y_mm: spin ? 1 : forward }, unit: 'mm',
      kind: 'position', positive: '左', negative: '右' },
    { label: spin ? '回った角度' : '止まったときの向き',
      axes: { final_yaw_deg: spin && condition.direction === 'right' ? -1 : 1 }, unit: '°',
      kind: spin ? 'turn' : 'position', positive: '左', negative: '右' },
  ];
}

function project(measure, lookup) {
  let total = 0;
  for (const [key, scale] of Object.entries(measure.axes)) {
    if (!scale) continue;
    const value = lookup(key);
    if (!Number.isFinite(value)) return null;
    total += scale * value;
  }
  return total;
}

function amount(value, unit) {
  return `${number(Math.abs(value))}${unit === '°' ? unit : ` ${unit}`}`;
}

function positionText(measure, value) {
  if (!Number.isFinite(value)) return '予測値なし';
  if (measure.kind === 'travel' || measure.kind === 'turn') {
    return value < 0 ? `反対向きに ${amount(value, measure.unit)}` : amount(value, measure.unit);
  }
  return number(Math.abs(value)) === '0' ? amount(0, measure.unit)
    : `${value > 0 ? measure.positive : measure.negative}に ${amount(value, measure.unit)}`;
}

function previewPath(trajectory) {
  const points = (trajectory ?? []).filter(point => Array.isArray(point) && point.length === 4 && point.every(Number.isFinite));
  if (points.length < 2) return null;
  const figure = node('figure');
  figure.className = 'guided-trajectory';
  const canvas = node('canvas');
  canvas.width = 600;
  canvas.height = 360;
  canvas.setAttribute('aria-label', '上から見た動きの予測。丸が出発位置、矢印が進行中の位置とロボットの向き。');
  const caption = node('figcaption', '上から見た動き　○ 出発位置　矢印 ロボットの位置と向き');
  const replay = node('button', 'もう一度見る');
  replay.type = 'button';
  figure.append(canvas, caption, replay);
  const context = canvas.getContext('2d');
  if (!context) return null;
  const start = points[0], finish = points.at(-1);
  const maxHorizontal = Math.max(25, ...points.map(point => Math.abs(point[2] - start[2])));
  const maxVertical = Math.max(25, ...points.map(point => Math.abs(point[1] - start[1])));
  const scale = Math.min(250 / maxHorizontal, 135 / maxVertical);
  const screen = point => [300 - (point[2] - start[2]) * scale, 180 - (point[1] - start[1]) * scale];

  function arrow(point, color) {
    const [x, y] = screen(point);
    const radians = point[3] * Math.PI / 180;
    context.save();
    context.translate(x, y);
    context.rotate(-radians);
    context.fillStyle = color;
    context.beginPath();
    context.moveTo(0, -26);
    context.lineTo(-12, 10);
    context.lineTo(0, 5);
    context.lineTo(12, 10);
    context.closePath();
    context.fill();
    context.restore();
  }

  function draw(point) {
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.beginPath();
    context.moveTo(...screen(start));
    for (const sample of points.slice(1)) context.lineTo(...screen(sample));
    context.strokeStyle = '#75a19e';
    context.lineWidth = 5;
    context.lineCap = 'round';
    context.stroke();
    arrow(start, '#a0b5b4');
    context.beginPath();
    context.arc(...screen(start), 12, 0, Math.PI * 2);
    context.strokeStyle = '#516d6c';
    context.lineWidth = 3;
    context.stroke();
    arrow(point, '#00756e');
  }

  function play() {
    cancelAnimationFrame(animationFrame);
    const duration = finish[0] - start[0];
    if (duration <= 0) {
      draw(finish);
      return;
    }
    const started = performance.now();
    const playbackMs = Math.max(1300, Math.min(4200, duration * 1000));
    function frame(now) {
      const progress = Math.min(1, (now - started) / playbackMs);
      const time = start[0] + progress * duration;
      const index = points.findIndex(sample => sample[0] >= time);
      if (index <= 0) draw(index === 0 ? start : finish);
      else {
        const previous = points[index - 1], next = points[index];
        const blend = (time - previous[0]) / (next[0] - previous[0] || 1);
        draw(previous.map((value, axis) => value + (next[axis] - value) * blend));
      }
      if (progress < 1) animationFrame = requestAnimationFrame(frame);
    }
    animationFrame = requestAnimationFrame(frame);
  }
  replay.addEventListener('click', play);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) draw(finish);
  else play();
  return figure;
}

function showSimulation(series) {
  cancelAnimationFrame(animationFrame);
  const { simulation, condition } = series;
  const box = byId('series-simulation');
  if (series.sim_phase === 'running') {
    box.replaceChildren(node('p', '予測が終わるまでお待ちください。この間は実機は動きません。'));
    return;
  }
  if (series.sim_phase === 'error' || !simulation) {
    box.replaceChildren(node('p', '「別の条件を試す」から条件を見直して、もう一度予測できます。'));
    if (series.sim_message) {
      const details = node('details');
      details.append(node('summary', 'エラーの詳細'), node('p', series.sim_message));
      box.append(details);
    }
    return;
  }
  const values = resultMeasures(condition).map(measure => {
    const value = project(measure, key => simulation?.metrics?.[key]);
    return `${measure.label} ${positionText(measure, value)}`;
  });
  const title = node('p');
  title.append(node('strong', '画面上の予測　'), document.createTextNode(values.join(' ／ ')));
  box.replaceChildren(title);
  if (simulation.physics === null) {
    box.append(node('p', '簡易予測です。車輪は滑らないと仮定して計算しています。'));
  }
  const pathPreview = previewPath(simulation.trajectory);
  if (pathPreview) box.append(pathPreview);
  if (simulation?.outcome === 'stopped') {
    box.append(node('p', '予測では指定した動きを最後まで続ける前に停止しました。この条件で実機の準備はできません。「別の条件を試す」から時間や速さを変えてください。'));
    if (simulation.stop_reason) box.append(node('p', simulation.stop_reason));
  }
  if (simulation?.method) {
    const details = node('details');
    details.append(node('summary', '予測の詳しい条件'));
    if (simulation.source) details.append(node('p', simulation.source));
    if (simulation.model_version) details.append(node('p', `すり合わせモデル ${simulation.model_version}`));
    if (simulation.inactive_model_version) {
      details.append(node('p', '車体モデルまたは制御ビルドが変わったため、公称モデルで予測しました。'));
    }
    details.append(node('p', simulation.method));
    if (simulation.frame) details.append(node('p', simulation.frame));
    box.append(details);
  }
}

function showJobs(jobs) {
  const area = byId('series-jobs');
  area.replaceChildren();
  if (!jobs.length) return;
  const list = node('ol');
  for (const job of jobs) {
    const result = job.result ?? {};
    const outcome = outcomes[result.outcome] || phases[job.phase] || job.phase;
    const reason = result.stop_reason || '';
    let message = '';
    if (result.outcome === 'stopped') {
      if (/Circle|operator/i.test(reason)) message = '手元の操作で中止しました。';
      else if (/yaw|deviation|bounds|clearance/i.test(reason)) message = '予定していた範囲から外れたため停止しました。';
      else message = '途中で止まりました。詳しい理由はこの回の詳細で確認できます。';
    } else if (result.outcome === 'unknown' || result.outcome === 'failed' || job.phase === 'error') {
      message = reason.startsWith('開始位置で右壁') ? reason : 'ロボットと接続先の状態を確認してください。';
    }
    const row = node('li', [outcome, message].filter(Boolean).join('　'));
    if (job.phase !== 'running') {
      const evidence = node('a', 'この回の詳細');
      evidence.href = `/motion/review/?${new URLSearchParams({ trial: job.id })}`;
      row.append(document.createTextNode('　'), evidence);
    }
    list.append(row);
  }
  area.append(list);
}

function compared(measure, metrics, complete) {
  const keys = Object.keys(measure.axes).filter(key => measure.axes[key]);
  const n = Math.min(...keys.map(key => metrics[key]?.n ?? 0));
  // A diagonal combines both coordinates. Only combine when both were measured for every run.
  if (keys.length > 1 && n !== complete) return { n: 0, error: null };
  return { n, error: project(measure, key => metrics[key]?.error), actual: project(measure, key => metrics[key]?.mean) };
}

function differenceText(measure, error) {
  if (number(Math.abs(error)) === '0') return '実機の平均は予測とほぼ同じでした。';
  const delta = amount(error, measure.unit);
  if (measure.kind === 'travel') return `実機は予測より平均 ${delta} ${error > 0 ? '長く' : '短く'}進みました。`;
  if (measure.kind === 'turn') return `実機は予測より平均 ${delta} ${error > 0 ? '多く' : '少なく'}回りました。`;
  const side = error > 0 ? measure.positive : measure.negative;
  if (measure.unit === '°') return `実機は予測より平均 ${side}に ${delta}向いて止まりました。`;
  return `実機は予測より平均 ${side}に ${delta}ずれました。`;
}

function showComparedPaths(area, simulation, identification) {
  const measured = identification?.trajectories ?? [];
  if (!measured.length) {
    if (identification?.phase === 'done') area.append(node('p', '比較に使える実機の位置記録がありませんでした。'));
    return;
  }
  const sim = simulation?.trajectory ?? [];
  const figure = node('figure');
  figure.className = 'guided-trajectory compared-trajectory';
  const canvas = node('canvas');
  canvas.width = 760;
  canvas.height = 330;
  canvas.setAttribute('aria-label', 'Simと実機の自己位置推定の軌跡。横軸は出発時の前方向、縦軸の上が左方向。');
  const label = node('label', '表示する走行 ');
  const picker = node('select');
  picker.add(new Option('すべて', 'all'));
  measured.forEach((run, index) => picker.add(new Option(`実機 ${run.attempt ?? index + 1} 回目`, String(index))));
  label.append(picker);
  const scaleLabel = node('label', ' 横ずれを10倍に拡大');
  const exaggerate = node('input');
  exaggerate.type = 'checkbox';
  scaleLabel.prepend(exaggerate);
  const legend = node('figcaption', '薄い点線がSim、色のついた線が実機の自己位置推定、丸印が終点。');
  area.append(node('h3', 'Simと実機の軌跡'));
  figure.append(label, scaleLabel, canvas, legend);
  area.append(figure);

  const context = canvas.getContext('2d');
  if (!context) return;
  const colors = ['#006b60', '#b4461d', '#485eb0'];
  function draw() {
    const shown = measured.map((run, index) => ({ segments: run.segments, color: colors[index % colors.length], index }))
      .filter(run => picker.value === 'all' || String(run.index) === picker.value);
    const points = [ [0, 0, 0], ...sim, ...shown.flatMap(run => run.segments.flat()) ];
    const factor = exaggerate.checked ? 10 : 1;
    const minX = Math.min(-10, ...points.map(p => p[1]));
    const maxX = Math.max(10, ...points.map(p => p[1]));
    const maxY = Math.max(20, ...points.map(p => Math.abs(p[2] * factor)));
    const scale = Math.min(660 / (maxX - minX), 238 / (2 * maxY));
    const screen = point => [380 + (point[1] - (minX + maxX) / 2) * scale, 154 - point[2] * scale * factor];
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.strokeStyle = '#b3c5c6';
    context.lineWidth = 1;
    const [sx, sy] = screen([0, 0, 0]);
    context.beginPath();
    context.moveTo(44, sy); context.lineTo(716, sy);
    context.moveTo(sx, 22); context.lineTo(sx, 276);
    context.stroke();
    context.fillStyle = '#43565b';
    context.font = '15px sans-serif';
    context.fillText('左 ↑', 13, 25);
    context.fillText('右 ↓', 13, 279);
    context.fillText('前 →', 702, 148);
    context.fillText('出発', Math.min(694, Math.max(44, sx)), sy + 20);
    const tick = 10 ** Math.floor(Math.log10((maxX - minX) / 3));
    context.fillText(`前後 ${number(tick)} mm`, 48, 307);
    context.fillText(`左右 ${number(tick / factor)} mm`, 266, 307);
    context.beginPath();
    context.moveTo(49, 316); context.lineTo(49 + tick * scale, 316);
    context.moveTo(257, 300); context.lineTo(257, 300 - tick * scale);
    context.stroke();
    const drawTrack = (segments, color, dash) => {
      context.strokeStyle = color;
      context.fillStyle = color;
      context.lineWidth = 2.5;
      context.setLineDash(dash);
      for (const segment of segments) {
        if (segment.length < 2) continue;
        context.beginPath();
        context.moveTo(...screen(segment[0]));
        for (const sample of segment.slice(1)) context.lineTo(...screen(sample));
        context.stroke();
      }
      const end = segments.at(-1)?.at(-1);
      if (end) {
        const [x, y] = screen(end);
        context.beginPath();
        context.arc(x, y, 4, 0, 2 * Math.PI);
        context.fill();
      }
      context.setLineDash([]);
    };
    if (sim.length) drawTrack([sim], '#788b94', [7, 5]);
    shown.forEach(run => drawTrack(run.segments, run.color, []));
  }
  picker.addEventListener('change', draw);
  exaggerate.addEventListener('change', draw);
  draw();
}


function showIdentification(area, result) {
  if (!result || result.phase === 'running') {
    area.append(node('p', '区間ごとの動きと車輪の追従を解析しています。'));
    return;
  }
  if (result.phase === 'error') {
    area.append(node('p', result.message));
    return;
  }
  const lateral = result.lateral ?? {};
  const wheels = Object.entries(result.wheels ?? {});
  const details = node('details');
  details.append(node('summary', '区間ごとの動きと車輪の追従'));
  const values = [
    ['往路が終わった位置', lateral.out_endpoint],
    ['折り返しの停止中に動いた量', lateral.turn_change],
    ['復路から終了までに動いた量', lateral.return_change],
  ];
  const list = node('dl');
  for (const [label, sample] of values) {
    if (!sample) continue;
    const mm = sample.mean_mm;
    const signed = mm === 0 ? '横ずれなし' : `${mm > 0 ? '左' : '右'}へ ${amount(mm, 'mm')}`;
    list.append(node('dt', label), node('dd', `${signed}（実機 ${sample.n} 回の平均）`));
  }
  if (list.children.length) details.append(list);
  if (wheels.length) {
    const count = wheels.filter(([, value]) => value.improved).length;
    details.append(node('p', `最初の2走で車輪の応答を推定し、残りの1走で確認しました。${wheels.length}輪のうち${count}輪で、輪速の予測誤差が減りました。`));
    const estimates = node('ul');
    for (const [wheel, value] of wheels) {
      const lag = value.response_ms ? `応答時定数の目安 ${value.response_ms} ms` : 'このログでは遅れを分離できませんでした';
      estimates.append(node('li', `車輪${wheel}は指令に対して ${value.gain} 倍。検証時の輪速誤差は ${value.baseline_rpm} → ${value.validation_rpm} rpm。${lag}。`));
    }
    details.append(estimates);
  } else {
    details.append(node('p', result.same_condition ? '車輪の応答を推定するには、3走分の指令と実測が必要です。' : '3走の制御版・設定・計画がそろったことを確認できず、車輪の同定を見送りました。'));
  }
  area.append(details);
}


function showProposal(area, series) {
  const proposal = series.proposal;
  if (!proposal || series.identification?.phase !== 'done') return;
  area.append(node('h3', '次の実験の提案'));
  if (proposal.phase === 'done') {
    const summary = node('dl');
    for (const [name, title] of [['hypothesis', '仮説'], ['experiment', '次のシム試験'], ['measurement', '比べる項目']]) {
      summary.append(node('dt', title), node('dd', proposal[name]));
    }
    area.append(summary);
    return;
  }
  if (proposal.phase === 'running') {
    area.append(node('p', '集計結果をもとに、次に試すことを考えています。'));
    return;
  }
  if (proposal.phase === 'needs_key') {
    area.append(node('p', 'SimSync専用のOpenAI APIキーを保存すると提案を使えます。'));
    return;
  }
  const feedback = node('p', proposal.message || '試験条件と集計値をOpenAIに送り、次のシム試験を1件提案します。');
  const button = node('button', proposal.phase === 'error' ? 'もう一度提案を作る' : '実験提案を作る');
  button.type = 'button';
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      await fetchJson('/motion/propose', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: series.id }) });
      await refresh();
    } catch (error) {
      feedback.textContent = error.message;
      button.disabled = false;
    }
  });
  area.append(feedback, button);
}


function showNightly(area, series) {
  if (!series.nightly_candidates && !series.nightly) return;
  area.append(node('h3', '次のシム比較'));
  const job = series.nightly;
  const enqueue = async (choice, now, button, status) => {
    button.disabled = true;
    try {
      await fetchJson('/motion/nightly', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: series.id, choice, now }) });
      await refresh();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      if (button.isConnected) button.disabled = Boolean(snapshot?.busy);
    }
  };
  if (job) {
    area.append(node('p', job.label));
    if (job.raw_imu_samples === 0) area.append(node('p', '実機との比較にはF405の推定姿勢を使います。この試験では生IMUの記録はありません。'));
    if (job.phase === 'queued') {
      const status = node('p', job.waiting_for_resources ? '他のシムが終わり、処理に空きができるまで待っています。' : '深夜シムに登録済みです。');
      const now = node('button', '今すぐシムで比較');
      now.disabled = Boolean(snapshot?.busy);
      now.addEventListener('click', () => enqueue(job.choice, true, now, status));
      area.append(status, now);
    }
    if (job.phase === 'running') area.append(node('p', '基準と変更後の条件を計算しています。'));
    if (job.phase === 'error') area.append(node('p', `試験を完了できませんでした。${job.message}`));
    if (job.phase === 'done') {
      const before = job.baseline, after = job.candidate;
      if (before.outcome !== 'completed' || after.outcome !== 'completed') {
        area.append(node('p', `途中で停止した条件があります（基準 ${outcomes[before.outcome]}、変更後 ${outcomes[after.outcome]}）。`));
        return;
      }
      const list = node('dl');
      for (const [axis, label, unit] of [
        ['final_x_mm', '前後', 'mm'], ['final_y_mm', '左右', 'mm'], ['final_yaw_deg', '向き', '°'],
      ]) {
        list.append(node('dt', label), node('dd', `${amount(before.errors[axis], unit)} → ${amount(after.errors[axis], unit)}`));
      }
      area.append(node('p', '実機3回の平均との帰着誤差を、基準 → 変更後の順で表示します。'), list);
    }
    if (!['done', 'error'].includes(job.phase)) return;
  }
  const label = node('label', job ? '別の変更項目 ' : '変更する項目 ');
  const picker = node('select');
  for (const [value, name] of Object.entries(series.nightly_candidates ?? {})) {
    if (job?.phase !== 'done' || job.choice !== value) picker.add(new Option(name, value));
  }
  if (!picker.options.length) return;
  if ([...picker.options].some(option => option.value === series.proposal?.candidate)) picker.value = series.proposal.candidate;
  label.append(picker);
  const now = node('button', '今すぐシムで比較');
  const later = node('button', '深夜シムに回す');
  now.type = later.type = 'button';
  now.disabled = later.disabled = Boolean(snapshot?.busy);
  const status = node('p', 'この試験と同じ速さ・距離で、基準と変更後を1回ずつシムで走らせます。');
  now.addEventListener('click', () => enqueue(picker.value, true, now, status));
  later.addEventListener('click', () => enqueue(picker.value, false, later, status));
  area.append(status, label, now, later);
}


function showRefinement(area, series) {
  const job = series.nightly;
  const result = series.refinement;
  if (!result && !(job?.phase === 'done' && (job.choice.startsWith('contact_') || job.choice.startsWith('steer_offset_')))) return;
  area.append(node('h3', 'モデルと深夜の制御比較'));
  if (result) {
    const profile = result.model;
    const summary = [];
    if (profile.friction != null) summary.push(`採用済みの摩擦係数は ${profile.friction} です。`);
    if (profile.steer_offset_deg != null) summary.push(`採用済みの斜行角オフセットは ${profile.steer_offset_deg}° です。`);
    summary.push(`モデル ${profile.version} を採用済み。確認した条件の通常予測と深夜比較に使います。`);
    area.append(node('p', summary.join('')));
    if (result.results?.cases) {
      const list = node('ul');
      for (const row of result.results.cases) {
        const value = row.outcome === 'completed'
          ? `帰着時の差は左右 ${amount(row.errors.final_y_mm, 'mm')}、向き ${amount(row.errors.final_yaw_deg, '°')}`
          : row.message || outcomes[row.outcome] || row.outcome;
        list.append(node('li', `${row.label}　${value}`));
      }
      area.append(list);
    } else {
      area.append(node('p', '午前0時30分に制御候補の比較を始めます。'));
    }
    if (!series.model_adoptable) return;
  }
  const status = node('p', series.model_adoptable ? '異なる2条件で横ずれの差が縮まりました。'
    : '別の速さまたは距離でも同じ物理候補を比べると、モデルに採用できるか確認できます。');
  area.append(status);
  if (!series.model_adoptable) return;
  const button = node('button', 'このモデルをシムの基準に採用');
  button.type = 'button';
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      await fetchJson('/motion/adopt-model', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: series.id }) });
      await refresh();
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  });
  area.append(button);
}


function showAnalysis(series) {
  const area = byId('series-analysis');
  area.replaceChildren();
  area.hidden = !series.complete;
  if (!series.complete) return;
  const complete = series.analysis?.completed ?? 3;
  const metrics = series.analysis?.metrics ?? {};
  area.append(node('h3', series.condition.mode === 'distance' ? '出発点に戻ったときの結果' : '実機と予測を比べた結果'));
  const results = node('dl');
  for (const measure of resultMeasures(series.condition)) {
    const { n, error, actual } = compared(measure, metrics, complete);
    let text = '実機の測定値と予測値をそろえられなかったため、比較できません。';
    if (n > 0 && Number.isFinite(error)) {
      text = differenceText(measure, error);
      if (series.condition.mode === 'distance' && measure.unit === 'mm' && Number.isFinite(actual)) {
        text = number(Math.abs(actual)) === '0' ? '平均では出発した位置に戻りました。'
          : `出発した位置より平均 ${positionText(measure, actual)}のところに戻りました。`;
        if (number(Math.abs(error)) !== '0') text += differenceText(measure, error);
      }
      if (n < complete) text += `（測れた ${n} 回で比較）`;
    }
    results.append(node('dt', measure.label), node('dd', text));
  }
  area.append(results);
  showComparedPaths(area, series.simulation, series.identification);
  showIdentification(area, series.identification);
  showProposal(area, series);
  showNightly(area, series);
  showRefinement(area, series);
}

const runnerMessages = {
  connecting: 'mini PCに接続しています。',
  checking_robot: '機体の電源状態と駆動基板を確認しています。',
  checking_sensors: 'センサーを起動し、試験の準備をしています。',
  wall_ready: '右壁を確認しました。コントローラーの入力待ちに切り替えています。',
  waiting_for_options: '準備完了。手元の OPTIONS を押してください。',
  power_requested: 'OPTIONSを受け付けました。走行許可を確認しています。',
  aligning: '走行許可が出ました。車輪をそろえています。',
  moving: '走行中です。',
  finishing: '停止を確認し、結果をまとめています。',
};


function render() {
  const series = snapshot?.series;
  const active = !editing && series;
  byId('simulation-panel').hidden = Boolean(active) || (!snapshot && !editing);
  seriesPanel.hidden = !active;
  resume.hidden = !editing || !series;
  resume.disabled = Boolean(pending);
  const formMessage = active ? '' : updateSimAvailability();
  const message = connectionMessage || actionMessage || formMessage;
  if (status.textContent !== message) status.textContent = message;
  if (!active) {
    showProgress(0);
    return;
  }

  const jobs = series.jobs ?? [];
  const completed = series.analysis?.completed ?? jobs.filter(job => job.result?.outcome === 'completed').length;
  const running = Boolean(series.batch_active || jobs.some(job => job.phase === 'running'));
  const noDistanceSetup = series.condition.mode === 'distance' && snapshot.distance_configured === false;
  const needsSetup = !snapshot.configured || noDistanceSetup;
  const simulationRunning = series.sim_phase === 'running';
  const simulationReady = series.sim_phase !== 'error' && !simulationRunning && Boolean(series.simulation);
  const simulationStopped = series.simulation?.outcome === 'stopped';
  const unavailable = !reachable || needsSetup || !simulationReady || simulationStopped;
  showProgress(series.complete ? 2 : simulationReady && !simulationStopped ? 1 : 0);
  byId('series-title').textContent = series.complete ? '比較結果'
    : simulationRunning ? '画面上で動きを予測しています'
    : !simulationReady ? '動きを予測できませんでした'
    : simulationStopped ? '予測では途中で停止しました' : `実機試験　完了 ${completed} / 3 回`;
  byId('series-condition').textContent = conditionText(series.condition);
  byId('hardware-actions').hidden = Boolean(series.complete || !simulationReady || simulationStopped);
  byId('controller-instructions').hidden = needsSetup;
  const setup = byId('first-setup');
  setup.hidden = !reachable || !needsSetup || simulationStopped;
  if (!setup.hidden) {
    setup.href = `/motion/setup/?${new URLSearchParams({ series: series.id, mode: series.condition.mode })}`;
  }
  nextRun.hidden = needsSetup;
  const activeJob = jobs.find(job => job.phase === "running");
  const remaining = Math.max(0, 3 - completed);
  nextRun.textContent = jobs.length ? `残り${remaining}回を試す` : '実機で3回試す';
  nextRun.disabled = unavailable || Boolean(pending || running || snapshot.busy || series.blocked_reason || series.complete);
  newSeries.hidden = simulationRunning;
  newSeries.disabled = Boolean(running || pending || snapshot.busy || simulationRunning);
  const hardwareMessage = pending === 'next' ? '実機試験の準備をしています。'
    : !reachable ? '試験サーバーに接続できません。'
    : running ? `実機 ${completed + 1} 回目。 ${runnerMessages[activeJob?.runner_stage] || '次の走行を準備しています。'}`
    : needsSetup ? '予測ができました。実機を使う前に、次の画面で「設定を探す」を押してください。'
    : series.blocked_reason || (snapshot.busy ? '別の試験が進行中です。' : series.batch_message || '');
  if (hwStatus.textContent !== hardwareMessage) hwStatus.textContent = hardwareMessage;
  const simulationSignature = JSON.stringify([series.id, series.sim_phase, series.simulation, series.sim_message]);
  if (simulationSignature !== lastSimulation) {
    lastSimulation = simulationSignature;
    showSimulation(series);
  }
  const signature = JSON.stringify([series.id, series.complete, series.analysis, series.identification, series.proposal, series.nightly, series.refinement, series.model_adoptable, snapshot.busy, jobs]);
  if (signature !== lastSeries) {
    lastSeries = signature;
    showJobs(jobs);
    showAnalysis(series);
  }
}

async function fetchJson(path, options = {}) {
  const response = await fetch(path, { cache: 'no-store', ...options, signal: AbortSignal.timeout(20000) });
  if (!response.ok) {
    const text = await response.text();
    let problem = text;
    try {
      const details = JSON.parse(text);
      problem = details.error || details.message || text;
    } catch {
      // Display the plain-text error from the workbench.
    }
    throw Error(problem || `HTTP ${response.status}`);
  }
  return response.json();
}

async function refresh() {
  const serial = ++refreshSerial;
  const selector = id ? `?${new URLSearchParams({ id })}` : '';
  try {
    const result = await fetchJson(`/motion/series${selector}`);
    if (serial !== refreshSerial) return;
    snapshot = result;
    reachable = true;
    if (snapshot.series?.id && snapshot.series.id !== id) {
      id = snapshot.series.id;
      setURL();
    }
    connectionMessage = id && !snapshot.series ? '指定の比較が見つかりません。試験条件を設定できます。' : '';
  } catch (error) {
    if (serial !== refreshSerial) return;
    reachable = false;
    connectionMessage = `試験状況を読み込めませんでした。${error.message}`;
  } finally {
    if (serial === refreshSerial) render();
  }
}

async function submit(kind, path, payload) {
  pending = kind;
  ++refreshSerial;
  actionMessage = kind === 'simulate' ? '動きを予測しています。' : '';
  render();
  try {
    const response = await fetchJson(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (kind === 'simulate') {
      id = response.id;
      editing = false;
      setURL();
    }
    actionMessage = '';
    await refresh();
  } catch (error) {
    await refresh();
    actionMessage = `${kind === 'simulate' ? 'シムの予測' : '実機の準備'}ができませんでした。${error.message}`;
  } finally {
    pending = undefined;
    render();
  }
}

simulateForm.addEventListener('submit', event => event.preventDefault());
simulateForm.addEventListener('input', () => {
  actionMessage = '';
  syncFields();
  render();
});
simulate.addEventListener('click', () => {
  if (simulate.disabled) return;
  if (!simulateForm.checkValidity()) byId('condition-settings').open = true;
  if (!simulateForm.reportValidity()) return;
  if (fields.rpm.valueAsNumber <= 0) {
    actionMessage = '指令回転数は 0 rpm より大きい値を指定してください。';
    render();
    fields.rpm.focus();
    return;
  }
  const condition = pickedMotion();
  const limit = condition.mode === 'distance' ? 'distance_m' : 'seconds';
  submit('simulate', '/motion/simulate', {
    ...condition,
    rpm: fields.rpm.valueAsNumber, [limit]: fields[limit].valueAsNumber,
  });
});
nextRun.addEventListener('click', () => {
  if (nextRun.disabled || !snapshot?.series) return;
  submit('next', '/motion/next', { id: snapshot.series.id, attempt: (snapshot.series.jobs?.length ?? 0) + 1 });
});
newSeries.addEventListener('click', () => {
  editing = true;
  actionMessage = '';
  setFields(snapshot?.series?.condition);
  setURL();
  render();
  fields.choice.focus();
});
resume.addEventListener('click', () => {
  editing = false;
  actionMessage = '';
  setURL();
  render();
  if (!nextRun.disabled) nextRun.focus();
});

async function poll() {
  if (!pending) await refresh();
  setTimeout(poll, 2000);
}
syncFields();
poll();

{
  const loopReturn = new URLSearchParams(location.search).get("return");
  const link = document.querySelector("#loop-return");
  if (link && loopReturn && /^\/loop\/\?task=[a-z_0-9]+&tab=(?:real|field)$/.test(loopReturn)) {
    link.href = loopReturn;
    link.hidden = false;
  }
}
