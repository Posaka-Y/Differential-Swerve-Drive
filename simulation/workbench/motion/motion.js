const form = document.getElementById('motion-form');
const fields = form.elements;
const start = document.getElementById('start');
const connection = document.getElementById('connection');
const notice = document.getElementById('notice');
const restoreConfig = document.getElementById('restore-config');
const historyPanel = document.getElementById('history-panel');
const showMoreHistory = document.getElementById('show-more-history');
const historyPageSize = 20;

const directions = {
  forward: '前', backward: '後', left: '左', right: '右',
  forward_left: '左前', forward_right: '右前',
  backward_left: '左後', backward_right: '右後',
};
const spinDirections = { left: '左旋回', right: '右旋回' };
const phaseLabels = { running: '試験中・現地操作待ち', done: '試験終了', error: 'エラー', interrupted: '中断' };
const outcomeLabels = { completed: '完了', stopped: '停止', unknown: '確認できず', failed: '失敗' };
const metricLabels = { final_x_mm: '終端 ΔX（mm）', final_y_mm: '終端 ΔY（mm）', final_yaw_deg: '終端 Δyaw（°）' };
const predictionKeys = ['prediction_source', ...Object.keys(metricLabels)];
const textKeys = ['rpm', 'seconds', 'distance_m', 'body', 'drive_tag'];
const pathLabels = { run: '試験フォルダ', log: 'ログ', report: '評価', summary: 'サマリー' };
const storageKey = 'simsync-motion-draft-v1';
const draftKeys = ['mode', 'motion', 'translateDirection', 'spinDirection', 'spinRpm', 'spinSweepDirection',
  ...textKeys, ...predictionKeys];
let draft = { mode: 'timed', motion: 'translate', translateDirection: 'forward', spinDirection: 'left',
  spinRpm: '30', spinSweepDirection: 'left' };
const sweepDirections = { forward: directions.forward, backward: directions.backward };
const spinTimeHint = document.getElementById('time-hint').textContent;
const sweepTimeHint = '片道の直進時間。出発点と折返し点で各 360° 旋回して戻ります。';
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  for (const key of draftKeys) {
    if (typeof saved?.[key] === 'string') draft[key] = saved[key];
  }
} catch {
  // The page can still run with the current form values if storage is unavailable.
}
if (!['timed', 'distance'].includes(draft.mode)) draft.mode = 'timed';
if (!['translate', 'spin', 'map_sweep'].includes(draft.motion)) draft.motion = 'translate';
if (!Object.hasOwn(spinDirections, draft.spinSweepDirection)) draft.spinSweepDirection = 'left';
if (draft.mode === 'distance') draft.motion = 'translate';

let state;
let connected = false;
let sending = false;
let activeRefresh;
let lastLatest;
let lastHistory;
let historyLimit = historyPageSize;
let submittedJob;

function directionKey(motion) {
  return motion === 'spin' ? 'spinDirection' : 'translateDirection';
}

function renderDraft() {
  const distance = draft.mode === 'distance';
  const spin = draft.motion === 'spin';
  const sweep = draft.motion === 'map_sweep';
  const choices = distance ? { forward: directions.forward } : spin ? spinDirections : sweep ? sweepDirections : directions;
  fields.mode.value = draft.mode;
  fields.motion.value = draft.motion;
  fields.direction.replaceChildren(...Object.entries(choices).map(([value, label]) => new Option(label, value)));
  const direction = draft[directionKey(draft.motion)];
  if (Object.hasOwn(choices, direction)) fields.direction.value = direction;
  else if (sweep) fields.direction.value = 'forward';
  fields.direction.disabled = distance;
  document.getElementById('timed-field').hidden = fields.seconds.disabled = distance;
  const timeHint = document.getElementById('time-hint');
  timeHint.hidden = !spin && !sweep;
  timeHint.textContent = sweep ? sweepTimeHint : spinTimeHint;
  document.getElementById('distance-field').hidden = fields.distance_m.disabled = !distance;
  document.getElementById('spin-rpm-field').hidden = fields.spin_rpm.disabled = !sweep;
  document.getElementById('spin-direction-field').hidden = fields.spin_direction.disabled = !sweep;
  fields.spin_rpm.value = draft.spinRpm ?? '30';
  fields.spin_direction.value = draft.spinSweepDirection;
  fields.rpm.min = distance ? 5 : spin || sweep ? 6 : 0;
  fields.rpm.max = distance ? 200 : spin || sweep ? 40 : 100;
  document.getElementById('rpm-hint').textContent = sweep ? '並進 6〜40 rpm（片道 2 m 以内）'
    : distance || spin ? `${fields.rpm.min}〜${fields.rpm.max} rpm` : '0 rpm より大きく、100 rpm 以下。指令の移動距離は 2 m 以内。';
  for (const key of [...textKeys, ...predictionKeys]) {
    fields[key].value = draft[key] ?? '';
  }
}

function saveDraft() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(draft));
  } catch {
    // Keeping the current draft in memory also supports browsers with storage disabled.
  }
}

function setNotice(message, error = false) {
  notice.textContent = message;
  notice.dataset.error = String(error);
}

function updateAvailability() {
  restoreConfig.disabled = !connected || !state?.configured;
  const noDistance = draft.mode === 'distance' && state?.distance_configured === false;
  start.disabled = sending || !connected || !state?.configured || Boolean(state.busy) || noDistance;
  let message = '試験条件を送信できます。';
  if (sending) message = '試験条件を送信しています。';
  else if (!connected) message = '試験サーバーに接続できません。接続を確認しています。';
  else if (!state.configured || noDistance) message = state.configuration_message ||
    (noDistance ? '距離試験には右壁の設定が必要です。' : '試験サーバーの設定が必要です。');
  else if (state.busy) message = '試験中です。終了すると次の試験を送信できます。';
  if (connection.textContent !== message) connection.textContent = message;
}

function pasteRequest(request) {
  const motion = ['spin', 'map_sweep'].includes(request.motion) ? request.motion : 'translate';
  const mode = request.mode === 'distance' ? 'distance' : 'timed';
  Object.assign(draft, { motion, mode, [directionKey(motion)]: request.direction });
  if (motion === 'map_sweep') {
    draft.spinRpm = request.spin_rpm == null ? '30' : String(request.spin_rpm);
    draft.spinSweepDirection = Object.hasOwn(spinDirections, request.spin_direction) ? request.spin_direction : 'left';
  }
  for (const key of textKeys) {
    if (request[key] != null) draft[key] = String(request[key]);
  }
  draft.prediction_source = request.prediction?.source ?? '';
  for (const key of Object.keys(metricLabels)) {
    const value = request.prediction?.metrics?.[key];
    draft[key] = value == null ? '' : String(value);
  }
  renderDraft();
  saveDraft();
  updateAvailability();
  setNotice('試験条件を読み込みました。そのまま送信するか、変更する項目だけを編集できます。');
  fields.rpm.focus();
}

function element(tag, value) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  return node;
}

function appendItem(list, label, value, code = false) {
  if (value == null || value === '') return;
  const cell = element('dd');
  cell.append(code ? element('code', value) : document.createTextNode(value));
  list.append(element('dt', label), cell);
}

function trialCard(job) {
  const card = element('article');
  const result = job.result || {};
  const request = job.request || {};
  const archived = job.archived || request.motion === 'archived_profile';
  const sweep = request.motion === 'map_sweep';
  const motionLabel = request.motion === 'spin' ? 'その場旋回' : sweep ? '全周マップ収録' : '並進';
  const direction = (request.motion === 'spin' ? spinDirections : directions)[request.direction];
  const limit = request.mode === 'distance' ? `片道 ${request.distance_m} m` : `${request.seconds} 秒`;
  const sweepSpin = sweep
    ? `旋回 ${request.spin_rpm ?? 30} rpm ${spinDirections[request.spin_direction ?? 'left'] ?? request.spin_direction}` : null;
  card.append(element('h3', phaseLabels[job.phase] || job.phase));
  if (job.created) {
    const time = element('time');
    const date = new Date(job.created);
    time.dateTime = job.created;
    time.textContent = Number.isNaN(date.getTime()) ? job.created : date.toLocaleString('ja-JP');
    card.append(time);
  }
  if (archived) {
    card.append(element('p', ['過去ログ', request.profile_label || job.archive?.profile_label || '記録済みプロファイル'].join(' ／ ')));
  } else if (request.motion) {
    card.append(element('p', [motionLabel, direction, `${request.rpm} rpm`, limit, sweepSpin].filter(Boolean).join(' ／ ')));
  }
  const summary = element('dl');
  appendItem(summary, '結果', outcomeLabels[result.outcome] || result.outcome);
  appendItem(summary, '停止理由', result.stop_reason);
  appendItem(summary, '機体構成', request.body, true);
  appendItem(summary, '駆動版', request.drive_tag, true);
  if (typeof result.idle_verified === 'boolean') {
    appendItem(summary, '中央の停止確認', result.idle_verified ? 'idle・motor_en=0' : '未確認。現地で状態を確認してください。');
  }
  if (request.prediction) appendItem(summary, 'Sim予測の出典', request.prediction.source);
  if (summary.childNodes.length) card.append(summary);
  if (job.message && job.message !== result.stop_reason) card.append(element('p', job.message));
  const paths = element('dl');
  for (const [name, path] of Object.entries(result.paths || {})) {
    if (typeof path === 'string') appendItem(paths, pathLabels[name] || name, path, true);
  }
  if (paths.childNodes.length) {
    const details = element('details');
    details.append(element('summary', 'ログ・評価の保存先'), paths);
    card.append(details);
  }
  if (job.phase !== 'running' && (request.motion || archived)) {
    const review = element('a', '試行の証跡を見る');
    review.href = `/motion/review/?${new URLSearchParams({ trial: job.id })}`;
    const evidence = element('p');
    evidence.append(review);
    card.append(evidence);
    if (!archived && ['translate', 'spin', 'map_sweep'].includes(request.motion)) {
      const button = element('button', 'この条件を読み込む');
      button.type = 'button';
      button.addEventListener('click', () => pasteRequest(request));
      card.append(button);
    }
  }
  return card;
}

function cardSignature(value) {
  return JSON.stringify(value, (key, data) => ['trace', 'inspection', 'metrics'].includes(key) ? undefined : data);
}

function renderJobs(jobs) {
  const latest = jobs[0];
  const previous = jobs.slice(1, historyLimit + 1);
  const latestSignature = cardSignature(latest);
  if (latestSignature !== lastLatest) {
    lastLatest = latestSignature;
    document.getElementById('latest').replaceChildren(
      latest ? trialCard(latest) : document.createTextNode('まだ試験結果はありません。'));
  }
  const historySignature = cardSignature(previous);
  if (historySignature !== lastHistory) {
    lastHistory = historySignature;
    document.getElementById('history').replaceChildren(...previous.map(trialCard));
    historyPanel.hidden = !previous.length;
  }
  const remaining = jobs.length - 1 - previous.length;
  showMoreHistory.hidden = remaining <= 0;
  if (remaining > 0) {
    showMoreHistory.textContent = `過去の試験をさらに表示（残り ${remaining} 件）`;
  }
  if (submittedJob && jobs.some(job => job.id === submittedJob && job.phase !== 'running')) {
    submittedJob = undefined;
    setNotice('');
  }
}

async function refreshState() {
  if (activeRefresh) return activeRefresh;
  activeRefresh = (async () => {
    try {
      const response = await fetch('/motion/state', { cache: 'no-store', signal: AbortSignal.timeout(6000) });
      if (!response.ok) throw Error(response.status);
      state = await response.json();
      for (const key of ['body', 'drive_tag']) {
        if (draft[key] == null && state.defaults?.[key] != null) {
          draft[key] = fields[key].value = String(state.defaults[key]);
        }
      }
      renderJobs(state.jobs);
      connected = true;
    } catch {
      connected = false;
    } finally {
      updateAvailability();
    }
  })();
  try {
    await activeRefresh;
  } finally {
    activeRefresh = undefined;
  }
}

function clearPrediction() {
  if (!predictionKeys.some(key => draft[key])) return false;
  for (const key of predictionKeys) fields[key].value = draft[key] = '';
  return true;
}

restoreConfig.addEventListener('click', () => {
  const keys = ['body', 'drive_tag'];
  if (keys.some(key => draft[key] !== String(state.defaults[key] ?? ''))) {
    const cleared = clearPrediction();
    for (const key of keys) fields[key].value = draft[key] = String(state.defaults[key] ?? '');
    setNotice(cleared ? '接続設定の既定値を読み込み、予測値を消去しました。' : '接続設定の既定値を読み込みました。');
    saveDraft();
  }
});

showMoreHistory.addEventListener('click', () => {
  historyLimit += historyPageSize;
  renderJobs(state.jobs);
});

form.addEventListener('submit', event => event.preventDefault());
form.addEventListener('input', event => {
  const name = event.target.name;
  if (!predictionKeys.includes(name) && clearPrediction()) {
    setNotice('試験条件を変更したため、予測値を消去しました。');
  }
  if (name === 'mode' || name === 'motion') {
    draft[event.target.name] = event.target.value;
    if (event.target.name === 'mode' && draft.mode === 'distance') draft.motion = 'translate';
    if (event.target.name === 'motion' && ['spin', 'map_sweep'].includes(draft.motion)) draft.mode = 'timed';
    renderDraft();
  } else if (event.target.name === 'direction') {
    draft[directionKey(draft.motion)] = event.target.value;
  } else if (name === 'spin_rpm') {
    draft.spinRpm = event.target.value;
  } else if (name === 'spin_direction') {
    draft.spinSweepDirection = event.target.value;
  } else {
    draft[event.target.name] = event.target.value;
  }
  saveDraft();
  updateAvailability();
});

start.addEventListener('click', async () => {
  if (start.disabled) return;
  const invalidInput = form.querySelector('input:invalid');
  if (invalidInput?.closest('details')) invalidInput.closest('details').open = true;
  if (!form.reportValidity()) return;
  if (fields.rpm.valueAsNumber <= 0) {
    setNotice('指令回転数は 0 rpm より大きい値を入力してください。', true);
    fields.rpm.focus();
    return;
  }
  const durationKey = draft.mode === 'distance' ? 'distance_m' : 'seconds';
  const payload = {
    mode: draft.mode,
    motion: draft.motion,
    direction: fields.direction.value,
    rpm: fields.rpm.valueAsNumber,
    [durationKey]: fields[durationKey].valueAsNumber,
    body: fields.body.value.trim(),
    drive_tag: fields.drive_tag.value.trim(),
  };
  if (draft.motion === 'map_sweep') {
    payload.spin_rpm = fields.spin_rpm.value === '' ? 30 : fields.spin_rpm.valueAsNumber;
    payload.spin_direction = fields.spin_direction.value;
  }
  const source = fields.prediction_source.value.trim();
  const metrics = Object.fromEntries(Object.keys(metricLabels)
    .filter(key => fields[key].value !== '').map(key => [key, fields[key].valueAsNumber]));
  if (source || Object.keys(metrics).length) {
    if (!source || !Object.keys(metrics).length) {
      document.getElementById('prediction').open = true;
      setNotice('Simの予測を記録するには、出典と終端の予測値を1項目以上入力してください。', true);
      (source ? fields.final_x_mm : fields.prediction_source).focus();
      return;
    }
    payload.prediction = { source, metrics };
  }
  sending = true;
  setNotice('');
  updateAvailability();
  try {
    const response = await fetch('/motion/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(12000),
    });
    if (!response.ok) {
      let message = await response.text();
      try {
        const detail = JSON.parse(message);
        message = detail.message || detail.error || message;
      } catch {
        // Plain-text error responses can be shown as received.
      }
      setNotice(message || `条件の送信に失敗しました（HTTP ${response.status}）。`, true);
    } else {
      submittedJob = (await response.json()).id;
      setNotice('試験条件を送信しました。現地の準備を確認し、手元の Options で開始してください。');
    }
  } catch {
    setNotice('送信結果を確認できませんでした。試験状況と現地端末を確認してください。', true);
  } finally {
    // Let any GET that began before the POST finish, then fetch the current state.
    await activeRefresh;
    await refreshState();
    sending = false;
    updateAvailability();
  }
});

async function poll() {
  if (!sending) await refreshState();
  setTimeout(poll, 2000);
}

renderDraft();
poll();
