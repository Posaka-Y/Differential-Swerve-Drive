"use strict";
const get = id => document.getElementById(id);
if (location.protocol !== "file:") {
  get("home").hidden=false;
  get("sshPanel").hidden=false;
}
const phases = {outbound:"往路終端", turnaround:"折返し静止", return:"復路終端", return_settled:"帰着静止"};
const fields = [["forward","前後位置（F405）","mm"], ["lateral","横ずれ（右壁）","mm"],
                ["relative_yaw","相対方位（F405）","deg"], ["wall_yaw","相対方位（右壁）","deg"]];
const runs = {real: [], sim: []};

function readReport(report, source) {
  if (report.schema_version !== 2 || !Array.isArray(report.trials) || !report.trials.length ||
      !Array.isArray(report.straight_evaluation)) throw Error("直動評価器の schema_version 2 の JSON を選んでください");
  if (source === "real" && report.simsync?.source === "PhysX") throw Error("実機欄にシムの記録が選ばれています");
  return report.trials.map((trial, index) => {
    const evaluation = report.straight_evaluation[index];
    if (!evaluation || evaluation.trial !== trial.trial || !Array.isArray(evaluation.stages) ||
        !Number.isFinite(trial.leg_m) || !Number.isFinite(trial.wheel_rpm))
      throw Error("試行条件または区間の評価値が不足しています");
    return {...trial, stages:evaluation.stages, invertedLidar:report.simsync?.inverted===true};
  });
}
function options(side) {
  const select = get(side+"Trial");
  select.replaceChildren(...runs[side].map((run,i) =>
    new Option(run.name+" · "+run.leg_m+" m · "+run.wheel_rpm+" rpm", i)));
}
function row(parent, values, tag="td") {
  const tr = parent.insertRow();
  for (const value of values) {
    const cell = document.createElement(tag);
    cell.textContent = value;
    tr.append(cell);
  }
}
function render() {
  const real = runs.real[get("realTrial").selectedIndex];
  const sim = runs.sim[get("simTrial").selectedIndex];
  const results = get("results");
  results.replaceChildren();
  const match = real && sim && Math.abs(real.leg_m-sim.leg_m)<1e-6 && real.wheel_rpm===sim.wheel_rpm;
  get("message").textContent = !real ? "実機ログを選ぶと差が表示されます。" :
    match ? "差は実機値からシム値を引いた値です。" : "距離または回転数が異なるため、差は表示していません。";
  if (real?.stop_reason) get("message").textContent += " 終了理由: " + real.stop_reason;
  if (sim?.invertedLidar) get("message").textContent += " 低位置反転CADのシムです。実機ログの取付版も照合してください。";
  for (const [phase,title] of Object.entries(phases)) {
    const stages = [real,sim].map(run => run?.stages.find(s=>s.stage===phase));
    const table = document.createElement("table");
    table.createCaption().textContent=title;
    row(table,["観測量","実機","シム","差"],"th");
    row(table,["区間状態", ...stages.map(s=>s?.status ?? "—"),""]);
    for(const [key,label,unit] of fields) {
      const values = stages.map(stage => {
        const obs=stage?.[key];
        return obs?.unit===unit && obs.status==="observed" && Number.isFinite(obs.value) ? obs.value : null;
      });
      const [a,b]=values;
      const delta=match && stages.every(s=>s?.status==="complete") && a!==null && b!==null ? a-b : null;
      row(table,[label+" "+unit,...[...values,delta].map(v=>v===null?"—":v.toFixed(2))]);
    }
    results.append(table);
  }
}
for (const report of straightReferences) runs.sim.push(...readReport(report,"sim"));
for (const side of ["real","sim"]) {
  options(side);
  get(side+"Trial").onchange=render;
  get(side+"File").onchange=async event=>{
    const file=event.target.files[0];
    if (!file) return;
    try {
      const loaded=readReport(JSON.parse(await file.text()),side);
      const first = side==="real" ? 0 : runs.sim.length;
      if (side==="real") runs.real=loaded;
      else runs.sim.push(...loaded);
      options(side);
      get(side+"Trial").selectedIndex=first;
      render();
    } catch(error) {
      if (side==="real") { runs.real=[]; options(side); }
      render();
      get("message").textContent=file.name+" を読み込めません。"+error.message;
    }
    event.target.value="";
  };
}
render();


async function importRun(event) {
  event.preventDefault();
  const git=event.target.id==="gitPull";
  for (const b of get("sshPanel").querySelectorAll("button")) b.disabled=true;
  get("message").textContent="終了済みログを取得しています…";
  try {
    const response=await fetch(git ? "/straight/git" : "/straight/pull", {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(git ? Object.fromEntries(new FormData(event.target)) : get("remoteDir").value.trim())});
    if (!response.ok) throw Error(await response.text());
    runs.real=readReport(await response.json(),"real");
    const id=response.headers.get("Content-Location")?.split("/").pop();
    if (/^[0-9a-f]{64}$/.test(id)) history.replaceState(null,"","#"+id);
    options("real");
    render();
  } catch(error) {
    runs.real=[];
    options("real");
    render();
    get("message").textContent=error.message;
  } finally {
    for (const b of get("sshPanel").querySelectorAll("button")) b.disabled=false;
  }
}
get("pull").onsubmit=importRun;
get("gitPull").onsubmit=importRun;

async function openSavedRun() {
  const id=location.hash.slice(1);
  if (location.protocol==="file:" || !/^[0-9a-f]{64}$/.test(id)) return;
  try {
    const response=await fetch("/straight/result/"+id);
    if (!response.ok) throw Error("保存済みの評価が見つかりません");
    runs.real=readReport(await response.json(),"real");
    options("real");
    render();
  } catch(error) {
    get("message").textContent=error.message;
  }
}
openSavedRun();
