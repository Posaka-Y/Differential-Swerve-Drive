"use strict";

const byId = (id) => document.getElementById(id);
const canvas = byId("scan");
const ctx = canvas.getContext("2d");
const radiusControl = byId("radius");
const freezeButton = byId("freeze");
let latest = null;
let frozen = null;

function draw() {
  const {width, height} = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const pixelWidth = Math.round(width * dpr);
  const pixelHeight = Math.round(height * dpr);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const radius = Number(radiusControl.value);
  const x = width / 2;
  const y = height / 2;
  const scale = Math.max(1, Math.min(x, y) - 38) / radius;
  const step = radius === 1 ? 0.25 : radius === 30 ? 10 : radius === 2 ? 0.5 : radius / 5;
  ctx.strokeStyle = "#243c4d";
  ctx.fillStyle = "#8faabd";
  ctx.font = "13px system-ui";
  for (let meters = step; meters <= radius; meters += step) {
    ctx.beginPath();
    ctx.arc(x, y, meters * scale, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillText(`${meters} m`, x + 7, y + meters * scale - 5);
  }
  ctx.beginPath();
  ctx.moveTo(x, y - radius * scale);
  ctx.lineTo(x, y + radius * scale);
  ctx.moveTo(x - radius * scale, y);
  ctx.lineTo(x + radius * scale, y);
  ctx.stroke();
  ctx.textAlign = "center";
  ctx.fillText("前方 +X", x, y - radius * scale - 11);
  ctx.textAlign = "left";
  ctx.fillText("左 +Y", Math.max(8, x - radius * scale), y - 9);
  ctx.fillStyle = "#e4f3fd";
  ctx.beginPath();
  ctx.arc(x, y, 3, 0, Math.PI * 2);
  ctx.fill();

  const active = frozen || latest;
  const scan = active?.scan;
  let count = 0;
  let front = null;
  if (scan) {
    let bestAngle = Infinity;
    ctx.fillStyle = frozen ? "#f0bd7e" : "#6cf4d4";
    scan.ranges.forEach((range, index) => {
      const angle = scan.angle_min + index * scan.angle_increment;
      const offset = Math.abs(Math.atan2(Math.sin(angle), Math.cos(angle)));
      if (offset < bestAngle) {
        bestAngle = offset;
        front = range;
      }
      if (range === null || range > radius) return;
      ctx.fillRect(x - Math.sin(angle) * range * scale - 1,
                   y - Math.cos(angle) * range * scale - 1, 2, 2);
      count++;
    });
    if (bestAngle > Math.abs(scan.angle_increment) / 2 + 1e-6) front = null;
  }
  byId("frame").textContent = scan?.frame_id || "—";
  byId("points").textContent = scan ? `${count.toLocaleString()} / ${scan.ranges.length.toLocaleString()}` : "—";
  byId("front").textContent = front === null ? "—" : `${front.toFixed(3)} m`;
  byId("rate").textContent = latest?.hz ? `${latest.hz.toFixed(1)} Hz` : "—";
  const overlay = byId("overlay");
  overlay.hidden = Boolean(scan);
  overlay.textContent = latest?.error || (latest?.age_ms == null ? "スキャン待ち" : "スキャン受信が途切れました");
  const status = byId("status");
  const live = Boolean(latest?.scan);
  status.textContent = frozen ? (live ? "表示一時停止中" : "表示一時停止中 · 入力停止")
    : live ? "受信中" : latest?.error ? "接続エラー" : "スキャン待ち";
  status.dataset.live = live && !frozen;
  freezeButton.disabled = !scan;
}

async function poll() {
  try {
    const response = await fetch("/scan", {signal: AbortSignal.timeout(1500)});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    latest = await response.json();
    byId("source").textContent = latest.source;
  } catch {
    latest = {error: "ビューアのサーバーに接続できません"};
  } finally {
    draw();
    setTimeout(poll, 50);
  }
}

freezeButton.addEventListener("click", () => {
  frozen = frozen ? null : latest;
  freezeButton.setAttribute("aria-pressed", Boolean(frozen));
  freezeButton.textContent = frozen ? "ライブ表示に戻す" : "表示を一時停止";
  draw();
});
radiusControl.addEventListener("change", draw);
new ResizeObserver(draw).observe(canvas);
poll();
