const groupPicker = document.getElementById('group');
const trialPicker = document.getElementById('trial');
const refresh = document.getElementById('refresh');
const noiseForm = document.getElementById('noise');
const noiseDownload = document.getElementById('noise-download');
const noiseStatus = document.getElementById('noise-status');
const initialTrial = new URLSearchParams(location.search).get('trial');

const axes = {
  final_x_mm: 'ΔX（mm）', final_y_mm: 'ΔY（mm）', final_yaw_deg: 'Δyaw（°）',
};
const directions = {
  forward: '前', backward: '後', left: '左', right: '右', forward_left: '左前',
  forward_right: '右前', backward_left: '左後', backward_right: '右後',
};
const observationsLabels = {
  drive_share: '駆動電流指令の分担率', state_gap_std_ms: '状態受信間隔のばらつき',
  state_gap: '状態受信間隔のばらつき', lateral_drift_mm: '横ずれ', lateral_drift: '横ずれ', joint: '全観測値の組',
};
const outcomes = { completed: '完了', stopped: '停止', failed: '失敗', unknown: '結果未確認' };
const phases = { running: '試験中', interrupted: '中断', done: '終了', error: '失敗' };
const identityLabels = {
  mode: '終了条件', motion: '動き', direction: '方向', rpm: '回転数', seconds: '指令時間（秒）',
  profile_label: '記録済みプロファイル',
  distance_m: '片道距離（m）', body: '機体構成', drive_tag: '駆動版',
  launcher_sha256: 'ランナー SHA-256', site_id: '試験場所の識別子', test_stage: '試験段階',
  contact: '接地条件', odom_tag: 'オドメトリ版', odom_config_revision: 'オドメトリ設定版',
  drive_origin: '駆動原点', drive_polarity: '駆動極性', alignment_hash: '座標合わせのハッシュ',
  control: '制御コード', plan_sha256: '計画 SHA-256', wheel_cap_rpm: '車輪回転数の上限（rpm）',
  executed_distance_m: '実行された片道距離（m）', measurement: '測定方法', normal_deg: '右壁法線（°）', wall_m: '右壁距離（m）',
};
const startupLabels = {
  options_wait_ms: 'Options 待ち', power_request_to_armed_ms: '電源要求 → 運転許可',
  armed_to_steering_ready_ms: '運転許可 → 操舵準備',
  steering_ready_to_profile_ms: '操舵準備 → 指令プロファイル',
  power_request_to_ready_ms: '電源要求 → 準備完了',
  ready_to_arm_accept_ms: '準備完了 → ARM 受理', arm_accept_to_armed_ms: 'ARM 受理 → 運転許可',
};
const fmt = new Intl.NumberFormat('ja-JP', { maximumFractionDigits: 3 });
const ratioFmt = new Intl.NumberFormat('ja-JP', { maximumFractionDigits: 6 });
let groups = [];
let jobs = [];
let observationMethod;
let downloading = false;

function node(tag, value) {
  const item = document.createElement(tag);
  if (value != null) item.textContent = value;
  return item;
}

function dictionary(values) {
  const dl = node('dl');
  for (const [label, value] of values) {
    if (value != null && value !== '') dl.append(node('dt', label), node('dd', value));
  }
  return dl;
}

function detail(title, content) {
  const panel = node('details');
  panel.append(node('summary', title), content);
  return panel;
}

function number(value, key = '') {
  return Number.isFinite(value) ? (key.endsWith('_drive_share') ? ratioFmt : fmt).format(value) : '—';
}

function table(label, headers, rows) {
  const scroller = node('div');
  scroller.className = 'review-table';
  scroller.tabIndex = 0;
  scroller.setAttribute('role', 'region');
  scroller.setAttribute('aria-label', label);
  const grid = node('table');
  const header = grid.createTHead().insertRow();
  for (const title of headers) {
    const th = node('th', title);
    th.scope = 'col';
    header.append(th);
  }
  const body = grid.createTBody();
  for (const [first, ...values] of rows) {
    const row = body.insertRow();
    const title = node('th', first);
    title.scope = 'row';
    row.append(title);
    for (const value of values) row.insertCell().textContent = value;
  }
  scroller.append(grid);
  return scroller;
}

function metricLabel(key) {
  const unit = /^u([1-3])_(drive_share|state_gap_std_ms)$/.exec(key);
  if (unit) return `ユニット ${unit[1]} ${unit[2] === 'drive_share' ? '駆動電流指令の分担率' : '状態受信間隔の標準偏差（ms）'}`;
  return axes[key] || (key === 'lateral_drift_mm' ? '横ずれ（mm）' : key);
}

function stats(label, values) {
  const rows = Object.entries(values ?? {}).filter(([, data]) => data.n > 0).map(([key, data]) =>
    [metricLabel(key), data.n ?? 0, number(data.mean, key), number(data.sample_sd, key), number(data.min, key), number(data.max, key)]);
  return rows.length ? table(label, ['指標', '件数', '平均', '標本標準偏差', '最小', '最大'], rows)
    : node('p', '集計できる終端の実測値がまだありません。');
}

function formatValue(key, value) {
  if (key === 'motion') {
    return { spin: 'その場旋回', translate: '並進', archived_profile: '記録済みプロファイル' }[value] || value;
  }
  if (key === 'mode') return value === 'distance' ? '距離（往復）' : value === 'timed' ? '時間' : value;
  if (key === 'direction') return directions[value] || value;
  if (typeof value === 'object' && value != null) return JSON.stringify(value);
  return value;
}

function conditions(identity) {
  identity = identity ?? {};
  if (identity.motion === 'archived_profile') {
    return ['過去ログ', identity.profile_label || '記録済みプロファイル', identity.body, identity.drive_tag].filter(Boolean).join(' ／ ');
  }
  const motion = formatValue('motion', identity.motion);
  const direction = formatValue('direction', identity.direction);
  let limit;
  if (identity.mode === 'distance' && identity.distance_m != null) limit = `片道 ${identity.distance_m} m`;
  if (identity.mode === 'timed' && identity.seconds != null) limit = `${identity.seconds} 秒`;
  return [motion, direction, identity.rpm == null ? null : `${identity.rpm} rpm`, limit,
    identity.body, identity.drive_tag].filter(Boolean).join(' ／ ');
}

function formatIssue(issue) {
  if (typeof issue === 'string') return issue;
  if (issue && typeof issue === 'object') {
    const message = issue.message || issue.reason || issue.code;
    if (message) return [issue.run_id, message].filter(Boolean).join('　');
    return JSON.stringify(issue);
  }
  return String(issue);
}

function issueList(issues) {
  const normalized = Array.isArray(issues) ? issues : Object.entries(issues ?? {}).map(([key, value]) => `${key}　${formatIssue(value)}`);
  if (!normalized.length) return null;
  const list = node('ul');
  for (const issue of normalized) list.append(node('li', formatIssue(issue)));
  return detail('集計・記録上の注記', list);
}

function currentGroup() {
  return groups.find(group => group.id === groupPicker.value);
}

function sampleCounts(group) {
  return [['終端変位', group.noise_sample_n ?? 0], ...Object.entries(group.observation_sample_n ?? {})
    .map(([key, value]) => [observationsLabels[key] || key, value])];
}

function canDownload(group) {
  return !downloading && group && sampleCounts(group).some(([, count]) => count >= 2);
}

function renderGroup() {
  const group = currentGroup();
  const summary = document.getElementById('group-summary');
  const observed = document.getElementById('observed');
  const residuals = document.getElementById('residuals');
  const observations = document.getElementById('observations');
  summary.replaceChildren();
  observed.replaceChildren();
  residuals.replaceChildren();
  observations.replaceChildren();
  observations.hidden = true;
  noiseDownload.disabled = !canDownload(group);
  noiseStatus.textContent = group
    ? `同じ条件での観測試行の件数。 ${sampleCounts(group)
        .map(([label, count]) => `${label} ${count} 件`).join(' ／ ')}。項目ごとに 2 件から生成できます。`
    : '試験条件を選ぶと利用可能な件数が表示されます。';
  if (!group) {
    summary.append(node('p', '集計できる試験はまだありません。'));
    return;
  }
  const counts = Object.entries(outcomes).map(([key, title]) => `${title} ${group.counts?.[key] ?? 0} 件`);
  summary.append(node('p', counts.join(' ／ ')));
  if (Object.keys(group.identity ?? {}).length) {
    summary.append(detail('機体・試験条件の内訳', dictionary(Object.entries(group.identity)
      .map(([key, value]) => [identityLabels[key] || key, formatValue(key, value)]))));
  }
  const issues = issueList(group.issues);
  if (issues) summary.append(issues);
  observed.append(stats('実測終端の統計', group.metrics));
  const sources = Object.entries(group.residuals ?? {});
  for (const [source, metrics] of sources) {
    residuals.append(node('h4', source), stats(`${source} の予測残差`, metrics));
  }
  if (!sources.length) residuals.append(node('p', '同じ試行に記録された予測と実測の組がまだありません。'));
  if (Object.values(group.observations ?? {}).some(stat => stat.n > 0)) {
    observations.hidden = false;
    observations.append(node('h3', '走行ログからの観測'), stats('走行ログの観測値', group.observations));
    if (observationMethod) observations.append(node('p', observationMethod));
  }
}

function dateLabel(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? (value ?? '') : date.toLocaleString('ja-JP');
}

function statusLabel(job) {
  const outcome = job.result?.outcome;
  return outcomes[outcome] || phases[job.phase] || outcome || job.phase;
}

function renderSensors(sensors) {
  const rows = [
    ['LiDAR スキャン', sensors?.lidar_scans],
    ['F405 オドメトリ カウント', sensors?.odom_counts],
    ['IMU', sensors?.imu],
  ];
  return dictionary(rows.map(([label, value]) => {
    if (value == null || value === false) return [label, '記録なし'];
    if (typeof value === 'object') return [label, JSON.stringify(value)];
    if (typeof value === 'number') return [label, value > 0 ? `${number(value)} 件` : '記録なし'];
    return [label, value === true ? '記録あり' : value];
  }));
}

function renderTrace(trace) {
  const content = node('div');
  if (!trace || trace.status === 'unavailable') {
    content.append(node('p', '照合できる L1/L2 の記録がありません。'));
    return content;
  }
  if (trace.method) content.append(node('p', trace.method));
  if (trace.source || trace.l1_input_samples != null) {
    content.append(dictionary([
      ['ログ', trace.source], ['L1 入力サンプル', trace.l1_input_samples],
      ['L1 走行入力サンプル', trace.l1_motion_input_samples], ['読取不可の行', trace.skipped_rows],
    ]));
  }
  const startup = Object.entries(trace.startup ?? {});
  if (startup.length) {
    content.append(node('h4', '開始までの記録'), dictionary(startup.map(([key, value]) =>
      [startupLabels[key] || key, `${number(value)} ms`])));
  }
  const coverage = Object.entries(trace.coverage ?? {});
  if (coverage.length) {
    content.append(node('h4', '駆動輪ごとの照合'), table('同一 sequence の照合件数',
      ['ユニット', '指令数', '適用を観測', '走行指令数', '適用を観測（走行）', '状態サンプル数', '指令→適用 中央値（ms）', '輪速誤差 中央値（rpm）'],
      coverage.map(([unit, values]) => [unit, values.command_sequences, values.applied_sequences_observed,
        values.moving_command_sequences, values.moving_applied_sequences_observed, values.state_samples,
        number(values.command_to_applied_median_ms), number(values.moving_command_wheel_error_median_rpm)])));
  }
  for (const [index, transition] of (trace.transitions ?? []).entries()) {
    const title = [`走行区間 ${index + 1}`, transition.kind || transition.event].filter(Boolean).join('　');
    const timing = dictionary([
      ['区間の長さ（ms）', number(transition.duration_ms)],
      ['区間開始 → L1 入力（ms）', number(transition.event_to_l1_input_ms)],
    ]);
    const values = Object.entries(transition.wheels ?? {});
    content.append(node('h4', title), timing);
    if (values.length) content.append(table(title, ['ユニット', '区間 → 指令（ms）', '指令 → 適用（ms）', '指令 → 輪速応答（ms）'],
      values.map(([unit, row]) =>
        [unit, number(row.event_to_command_ms), number(row.command_to_applied_ms), number(row.command_to_wheel_ms)])));
  }
  const measurements = Object.entries(trace.randomization_observations ?? {});
  if (measurements.length) {
    content.append(node('h4', '走行ログからの観測'), dictionary(
      measurements.map(([key, value]) => [metricLabel(key), number(value, key)])));
  }
  const methods = Object.entries(trace.randomization_methods ?? {});
  if (methods.length) content.append(detail('走行ログの集計方法', dictionary(
    methods.map(([key, value]) => [observationsLabels[key] || key, value]))));
  if (trace.limits) content.append(node('p', trace.limits));
  return content;
}

function residual(key, observed, predicted) {
  if (!Number.isFinite(observed) || !Number.isFinite(predicted)) return null;
  const delta = observed - predicted;
  if (key !== 'final_yaw_deg') return delta;
  const turns = delta / 360;
  const whole = Math.floor(turns);
  // At exactly half a turn, match the backend remainder's ties-to-even rule.
  return delta - 360 * (turns - whole === 0.5 && whole % 2 === 0 ? whole : Math.round(turns));
}

function renderTrial() {
  const content = document.getElementById('evidence');
  const job = jobs.find(row => row.id === trialPicker.value);
  content.replaceChildren();
  if (!job) {
    content.append(node('p', '確認できる試験履歴はまだありません。'));
    return;
  }
  const result = job.result ?? {};
  const inspection = job.inspection ?? result.inspection;
  const trace = job.trace ?? result.trace;
  const metrics = inspection?.metrics ?? result.metrics ?? {};
  const prediction = job.request?.prediction;
  content.append(dictionary([
    ['試行の出典', job.archived ? '過去ログ' : null],
    ['記録済みプロファイル', job.archive?.profile_label || job.request?.profile_label],
    ['結果', statusLabel(job)], ['停止理由', result.stop_reason || job.message],
    ['中央の停止確認', typeof result.idle_verified === 'boolean' ? (result.idle_verified ? 'idle・motor_en=0' : '未確認') : null],
    ['試行 ID', job.id], ['Sim 予測の出典', prediction?.source], ['実測の出典', result.metrics?.source || inspection?.identity?.measurement],
  ]));
  content.append(table('試行の終端変位', ['終端変位', '実測値', 'Sim 予測値', '残差'],
    Object.entries(axes).map(([key, label]) => {
      const observed = metrics[key];
      const predicted = prediction?.metrics?.[key];
      return [label, number(observed), number(predicted),
        number(residual(key, observed, predicted))];
    })));
  content.append(node('p', '開始時の車体系で前方が＋X、左が＋Y、反時計回りが＋yawです。— は観測または計算に必要な記録がない項目です。'));
  if (inspection?.valid_for_repeats === false) content.append(node('p', 'この試行はばらつきの集計対象から除外されています。'));
  if (job.archive) {
    const { run_id: runId, commit, tree_path: treePath, files } = job.archive;
    content.append(detail('取り込んだ記録の出典', dictionary([
      ['記録時の試行 ID', runId], ['Git コミット', commit], ['Git 内の保存先', treePath],
      ...Object.entries(files ?? {}),
    ])));
  }
  const issues = issueList(inspection?.issues);
  if (issues) content.append(issues);
  content.append(detail('センサー証跡', renderSensors(inspection?.sensors)),
    detail('L1/L2 の指令・応答タイミング', renderTrace(trace)));
  const paths = Object.entries(result.paths ?? {});
  if (paths.length) content.append(detail('ログ・評価の保存先', dictionary(paths)));
}

function renderTrials(preferred) {
  const group = currentGroup();
  const trialIds = group?.run_ids;
  const eligible = trialIds?.length ? jobs.filter(job => trialIds.includes(job.id)) : jobs;
  trialPicker.replaceChildren(...eligible.map(job =>
    new Option([dateLabel(job.created), statusLabel(job), conditions(job.request)].filter(Boolean).join('　'), job.id)));
  trialPicker.disabled = !eligible.length;
  if (eligible.some(job => job.id === preferred)) trialPicker.value = preferred;
  renderTrial();
}

async function fetchJson(url) {
  const response = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
  if (!response.ok) throw Error(await response.text() || `HTTP ${response.status}`);
  return response.json();
}

async function load() {
  refresh.disabled = true;
  const status = document.getElementById('review-status');
  status.textContent = '試験履歴を読み込んでいます。';
  const trial = trialPicker.value || initialTrial;
  const previousGroup = groupPicker.value;
  try {
    const [review, state] = await Promise.all([fetchJson('/motion/review-data'), fetchJson('/motion/state')]);
    groups = review.groups;
    observationMethod = review.observation_method;
    jobs = state.jobs;
    const groupLabels = groups.map(group => conditions(group.identity) || group.id);
    groupPicker.replaceChildren(...groups.map((group, index) => {
      const label = groupLabels[index];
      if (groupLabels.indexOf(label) === groupLabels.lastIndexOf(label)) return new Option(label, group.id);
      const first = jobs.find(job => job.id === group.run_ids?.[0]);
      return new Option(`${label} ／ ${first ? dateLabel(first.created) : group.id.slice(0, 8)}`, group.id);
    }));
    groupPicker.disabled = !groups.length;
    const selectedGroup = groups.find(group => group.id === previousGroup) ||
      groups.find(group => group.run_ids?.includes(trial));
    if (selectedGroup) groupPicker.value = selectedGroup.id;
    renderGroup();
    renderTrials(trial);
    status.textContent = `試験履歴 ${jobs.length} 件を読み込みました。`;
  } catch (error) {
    status.textContent = `試験履歴を読み込めませんでした。${error.message}`;
  } finally {
    refresh.disabled = false;
  }
}

groupPicker.addEventListener('change', () => {
  renderGroup();
  renderTrials();
});
trialPicker.addEventListener('change', renderTrial);
refresh.addEventListener('click', load);
noiseForm.addEventListener('submit', async event => {
  event.preventDefault();
  const group = currentGroup();
  if (!group || noiseDownload.disabled) return;
  downloading = true;
  noiseDownload.disabled = true;
  const params = new URLSearchParams({
    group: group.id, seed: noiseForm.elements.seed.value, count: noiseForm.elements.count.value,
  });
  try {
    const data = await fetchJson(`/motion/noise?${params}`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' }));
    const link = node('a');
    link.href = url;
    link.download = `simsync-observed-${params.get('seed')}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (currentGroup()?.id === group.id) noiseStatus.textContent = '実測ばらつきのサンプルを JSON に保存しました。';
  } catch (error) {
    if (currentGroup()?.id === group.id) noiseStatus.textContent = `JSON を取得できませんでした。${error.message}`;
  } finally {
    downloading = false;
    noiseDownload.disabled = !canDownload(currentGroup());
  }
});
load();
