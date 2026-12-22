"use strict";

const content = document.querySelector("#content");
const query = new URLSearchParams(location.search);
const task = query.get("task") || "straight_course";
const tabs = ["overview", "real", "sim", "night", "field"];
const tab = tabs.includes(query.get("tab")) ? query.get("tab") : "overview";
const title = s => s[0].toUpperCase() + s.slice(1);
const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
})[c]);
const finite = value => typeof value === "number" && Number.isFinite(value);
const fmt = (value, units="", digits=1) => finite(value) ? value.toFixed(digits) + (units ? " " + units : "") : "—";
const href = (view, id=task) => "/loop/?task=" + encodeURIComponent(id) + (view === "overview" ? "" : "&tab=" + encodeURIComponent(view));
const badge = verdict => `<span class="badge ${escape(verdict.status)}">${escape(verdict.headline)}</span>`;
const empty = message => `<div class="empty">${escape(message)}</div>`;
const panel = (heading, html) => `<section class="panel"><h2>${escape(heading)}</h2>${html}</section>`;
const detail = html => `<details class="panel"><summary>Details</summary>${html}</details>`;
const realLink = `/motion/?return=${encodeURIComponent(href("real"))}`;
let data;

async function api(path, payload) {
  const options = payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
  };
  const response = await fetch(path, options);
  if (!response.ok) {
    const raw = await response.text();
    let message = response.statusText;
    try { message = JSON.parse(raw).error || message; } catch (_) {
      if (response.headers.get("content-type")?.startsWith("text/plain")) message = raw;
    }
    throw new Error(message);
  }
  return response.json();
}

function action(verdict) {
  if (verdict.tab === "prompt") return `<button class="button primary" type="button" data-prompt="auto">${escape(verdict.action)}</button>`;
  return `<a class="button ${verdict.status === "ready" ? "" : "primary"}" href="${href(verdict.tab)}">${escape(verdict.action)}</a>`;
}

function taskHome(tasks) {
  return `<h1>Tasks</h1><div class="grid task-grid">${tasks.map(item => `
    <article class="task-card ${item.enabled ? "" : "disabled"}">
      <div class="row"><h2>${escape(item.title)}</h2>${item.enabled ? badge(item.verdict) : '<span class="badge">Coming soon</span>'}</div>
      ${item.enabled ? `<div class="row"><strong>${fmt(item.latest_mm,"mm")}</strong><a class="button" href="${href("overview",item.task)}">Open</a></div>${sparkline(item.sparkline)}` : ""}
    </article>`).join("")}</div>`;
}

function overview() {
  const v = data.verdict;
  return `<section class="banner row ${escape(v.status)}"><div><h1>${escape(v.headline)}</h1><p>${escape(v.subline)}</p></div>${data.enabled ? action(v) : ""}</section>
  <ol class="stages">${Object.entries(data.stages).map(([stage, value]) => `<li><a href="${href(stage.toLowerCase())}"><strong>${stage}</strong><small>${title(value.status)}${value.date ? " · "+escape(value.date) : ""}</small></a></li>`).join("")}</ol>
  ${panel("Error trend", errorTrend(false))}
  <div class="grid overview-grid">${panel("Real vs Sim", realComparison())}${panel("Last night", lastNight())}</div>
  <div class="stack overview-grid">${detail(errorTrend(true) + nightDetails())}</div>`;
}

function realTab() {
  const rows = data.series.map(row => [row.created?.slice(0,10), title(row.condition.direction), row.completed, ...["final_x_mm","final_y_mm","final_yaw_deg"].map((key,i)=>fmt(row.metrics[key]?.mean,i === 2 ? "°" : "mm"))]);
  return `<div class="stack"><div class="row"><h1>Real</h1><a class="button primary" href="${realLink}">Record real runs</a></div>
  ${panel("Recorded series", rows.length ? table(["Date","Direction","Completed","Return x","Return y","Return yaw"],rows) : empty("No recorded series."))}
  ${panel("Real vs Sim",realComparison())}</div>`;
}

function table(headers, rows) {
  return `<div class="table-wrap"><table><thead><tr>${headers.map(value=>`<th>${escape(value)}</th>`).join("")}</tr></thead>
  <tbody>${rows.map(row=>`<tr>${row.map(value=>`<td>${escape(value ?? "—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function simTab() {
  const current = data.model.current;
  const friction = current?.parameters?.friction;
  const latest = data.series[0];
  const candidates = data.model.candidates;
  return `<div class="stack"><h1>Sim</h1>${panel("Current model", current ?
    `<p>Adopted ${escape(current.accepted?.slice(0,10))}${friction ? ` · friction ${fmt(friction.center,"",2)} ± ${fmt(friction.half_width,"",2)}` : ""}</p>` : empty("Using the nominal model."))}
    ${panel("Real vs Sim",realComparison())}
    ${panel("Model candidates", candidates.length ? `<ul>${candidates.map(c=>`<li class="row"><span>${escape(c.version || "Saved candidate")}</span>
    ${c.series_id ? `<button type="button" class="button" data-model="adopt" data-series="${escape(c.series_id)}">Adopt</button>` : ""}</li>`).join("")}</ul>` : empty("No adoptable candidate."))}
    ${latest && latest.valid >= 3 ? `<div class="row"><button type="button" class="button primary" data-model="propose" data-series="${escape(latest.id)}">Re-fit model</button>
    <button type="button" class="button" data-model="nightly" data-series="${escape(latest.id)}">Compare floor contact</button></div>` : `<a class="button" href="${realLink}">Record real runs</a>`}
    <p id="sim-status" role="status" class="muted"></p>${detail(`<p>${escape(data.model.reason || data.model.night_issue)}</p><pre>${escape(JSON.stringify(current,null,2))}</pre>`)}</div>`;
}

const nightLabels = {exploring:"Running", validated:"Candidate passed", rejected:"No improvement",
  no_candidate:"Nothing to try", deadline_reached:"Out of time", failed:"Failed", running:"Running", completed:"Completed"};

function lastNight() {
  const last = data.nights[0];
  if (!last) return empty("No night runs yet.");
  const rounds = last.pdca.rounds || [];
  const diagnostic = last.pdca.diagnostics?.at(-1);
  const passed = rounds.filter(row=>row.evaluation?.passed);
  const best = passed.findLast ? passed.findLast(row=>row.plan.action==="validate") : [...passed].reverse().find(row=>row.plan.action==="validate");
  const scored = passed.filter(row=>finite(row.evaluation.objective)).sort((a,b)=>a.evaluation.objective-b.evaluation.objective)[0];
  const label = nightLabels[last.pdca.status || last.summary.status] || "Recorded";
  const fixed = last.summary.profile === "f405_validation";
  const alignment = last.manifest.task_id === "field_alignment";
  const robust = last.manifest.search_engine === "robust";
  const diagnosis = last.diagnostic_api || (last.summary.status === "completed"
    ? "no diagnostic recorded" : "checked after the final batch");
  const comparison = fixed ? Object.entries(last.summary.comparison || {}).map(([route, group]) => [
    route, group.pairs, ...["current", "176", "177"].map(arm => group.arms[arm].stops), group.common_success
  ]) : [];
  const field = fixed ? Object.entries(last.summary.field_reproduction || {}).map(([route, group]) => [
    route, group.arrivals + "/" + group.runs, fmt(group.median_overlap_s, "s", 2),
    group.first1_runs, fmt(group.median_first1_xy_rms_mm, "mm"), fmt(group.median_first1_wheel_abs_rms_rpm, "rpm")
  ]) : [];
  const reports = Object.entries(last.reports).map(([name,url])=>`<a href="${escape(url)}">${({"index.html":"Morning report","evidence.md":"Evidence","drift.json":"Drift data"})[name]}</a>`);
  return `<p><strong>${escape(last.date)}</strong> · ${label}${last.legacy ? " · Legacy run" : ""}</p>
  ${last.reviews?.total ? `<p>Review API · ${last.reviews.ok}/${last.reviews.total} successful · latest ${escape(last.reviews.latest)}</p>` : '<p>Review API · no review recorded</p>'}
  ${fixed || alignment || robust ? `<p>Astra · ${escape(diagnosis)}</p>` : ""}
  ${robust ? `<p>2 m/s control comparison · ${escape(last.summary.phase || "preparing")} · ${escape(last.summary.completed_trials || 0)} trials</p>
    <p>${escape(last.summary.panels || 0)} complete validation panels. Simulation only.</p>
    ${Object.keys(last.summary.validation || {}).length ? table(["Setting", "Runs", "Settled", "2 m/s both", "Returned", "All met"],
      Object.entries(last.summary.validation).map(([name,entry])=>[name,entry.score.runs,entry.score.settled,entry.score.both_fast,entry.score.returned,entry.score.success])) : ""}` : ""}
  ${alignment ? `<p>Field alignment · ${escape(last.summary.phase || "preparing")} · ${escape(last.summary.completed_trials || 0)} trials</p>
    <p>${last.summary.gate?.passed ? "Reproduction checks passed. Simulation only." :
      last.summary.gate ? "Reproduction checks failed. Candidate comparison on hold." :
      "Checking the current controller against field recordings."}</p>` : ""}
  ${last.summary.completed_runs ? `<p>${last.summary.completed_runs}${fixed ? "/"+escape(last.summary.planned_runs) : ""} runs · ${fixed?"F405 fixed comparison":escape(last.manifest.task_id)}</p>` : ""}
  ${fixed ? "<p>Field reproduction unverified. Hold candidate selection until the current controller matches the field logs.</p>" : ""}
  ${field.length ? `<p>Current controller · one recorded arrival per route on Dec 11. Median RMS over the first second of eligible runs.</p>
    ${table(["Route", "Sim arrivals", "Overlap", "≥ 1 s", "F405 position", "Wheel speed"], field)}` : ""}
  ${comparison.length ? table(["Route", "Matched", "Stops · current", "Stops · #176", "Stops · #177", "All settled"], comparison) : ""}
  ${rounds.length ? `<p>${rounds.length} ${rounds.length === 1 ? "round" : "rounds"} · ${passed.length} passed</p>` : ""}
  ${best || scored ? `<p>Best candidate · ${escape((best || scored).plan.choice)}</p>` : ""}
  ${diagnostic ? `<p>${escape(diagnostic.reason)}</p><p class="muted">${escape(diagnostic.next_check)}</p>` : ""}
  ${reports.length ? `<p class="report-links">${reports.join("")}</p>` : ""}`;
}

function nightDetails() {
  const last = data.nights[0];
  if (!last) return empty("No saved run details.");
  const rounds = (last.pdca.rounds || []).map((row,index) => [
    index+1, row.plan.action, row.plan.choice, row.evaluation.passed ? "Passed" : "Rejected",
    fmt(row.evaluation.objective,"",4), (row.evaluation.reasons || []).join(", "),
    Object.values(row.evaluation.comparisons || {}).map(c=>c.valid_pairs).filter(finite).join(" / "),
    fmt(finite(row.evaluation.effective_min_improvement_m) ? row.evaluation.effective_min_improvement_m*1000 : null,"mm",2)
  ]);
  const effective = Object.entries(last.pdca.aa_noise_floor_m || {}).map(([key,value])=>[key,fmt(value*1000,"mm",2)]);
  const summary = {model_ver:last.manifest.model_ver, ctrl_ver:last.manifest.ctrl_ver, fw_ver:last.manifest.fw_ver,
                   holdout_id:last.summary.drift?.points?.at(-1)?.holdout_id, sha256:last.manifest.sha256,
                   max_worst_delta:last.contract.max_worst_delta};
  return `${rounds.length ? table(["Round","Action","Candidate","Result","Objective","Reasons","Valid pairs","Threshold"],rounds) : ""}
  ${effective.length ? table(["Direction","A/A noise floor"],effective) : ""}
  <pre>${escape(JSON.stringify(summary,null,2))}</pre>
  <details><summary>Raw JSON</summary><pre>${escape(JSON.stringify(last,null,2))}</pre></details>`;
}

function pathOf(points) {
  return points.map(([x,y],index)=>`${index ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`).join(" ");
}

function sparkline(values) {
  if (!values.length) return "";
  const max = Math.max(...values,1);
  const points = values.map((value,i)=>[4+i*142/Math.max(1,values.length-1),27-value/max*21]);
  return `<svg class="spark" viewBox="0 0 150 30" role="img" aria-label="Recent comparable errors"><path class="candidate-line" d="${pathOf(points)}"/>
    <circle cx="${points.at(-1)[0]}" cy="${points.at(-1)[1]}" r="2.3" class="candidate-dot"/></svg>`;
}

function errorTrend(showNoise) {
  const {points, adoptions, field} = data.trend;
  if (!points.length && !field.length && !adoptions.length) return empty("No comparable night scores yet.");
  const dates = [...new Set([...points.map(p=>p.date), ...field.map(p=>p.date), ...adoptions])].sort();
  const values = points.flatMap(p=>[p.baseline,p.candidate,p.objective].filter(finite).map(v=>v*1000));
  values.push(...field.map(row=>row.value_mm));
  if (showNoise) values.push(...points.filter(p=>finite(p.candidate) && finite(p.noise)).flatMap(p=>[(p.candidate+p.noise)*1000,(p.candidate-p.noise)*1000]));
  const lo = Math.min(0,...values), hi = Math.max(1,...values);
  const chartWidth = window.matchMedia("(max-width: 600px)").matches ? 430 : 870;
  const left = 48, right = chartWidth-22, top = 30, bottom = 214;
  const x = date => dates.length === 1 ? (left+right)/2 : left + dates.indexOf(date) * (right-left)/(dates.length-1);
  const y = value => bottom - (value-lo)/(hi-lo)*(bottom-top);
  const changeLabels = new Set();
  const paths = [];
  for (const direction of new Set(points.map(row=>row.direction))) {
    const segments = [];
    let previous, segment;
    for (const point of points.filter(p=>p.direction === direction)) {
      const key = `${point.model_ver ?? ""}/${point.holdout_id ?? ""}`;
      if (key !== previous || !segment) {
        if (segment && key !== previous) changeLabels.add(point.date);
        segments.push(segment=[]);
      }
      segment.push(point);
      previous = key;
    }
    for (const segment of segments) {
      for (const [key, css] of [["baseline","baseline-line"],["candidate","candidate-line"]]) {
        let line = [];
        const flush = () => {
          if (line.length) {
            paths.push(`<path class="${css}" d="${pathOf(line)}"/>`);
            if (line.length === 1) paths.push(`<circle class="${key}-dot" cx="${line[0][0]}" cy="${line[0][1]}" r="3"/>`);
          }
          line = [];
        };
        for (const point of segment) {
          if (finite(point[key])) line.push([x(point.date), y(point[key]*1000)]);
          else flush();
        }
        flush();
      }
      if (showNoise) {
        let band = [];
        const flushBand = () => {
          if (band.length > 1) paths.unshift(`<path class="noise-band" d="${pathOf([
            ...band.map(p=>[x(p.date),y((p.candidate+p.noise)*1000)]),
            ...[...band].reverse().map(p=>[x(p.date),y((p.candidate-p.noise)*1000)])
          ])} Z"/>`);
          if (band.length === 1) {
            const [p]=band;
            paths.unshift(`<rect class="noise-band" x="${x(p.date)-7}" width="14" y="${y((p.candidate+p.noise)*1000)}" height="${y((p.candidate-p.noise)*1000)-y((p.candidate+p.noise)*1000)}"/>`);
          }
          band = [];
        };
        for (const p of segment) {
          if (finite(p.candidate) && finite(p.noise)) band.push(p);
          else flushBand();
        }
        flushBand();
      }
    }
  }
  const best = points.filter(p=>finite(p.candidate));
  const last = best.at(-1);
  const first = last && best.find(p=>p.direction===last.direction && p.holdout_id===last.holdout_id && p.model_ver===last.model_ver);
  const comparison = first && first !== last && first.candidate > 0 ?
    `${((last.candidate/first.candidate-1)*100).toFixed(0)}% vs first comparable night` : "";
  const ticks = Array.from({length:5},(_,i)=>lo+(hi-lo)*i/4);
  const labels = dates.filter((_,i)=> i===dates.length-1 || i%Math.max(1,Math.ceil(dates.length/6))===0);
  return `<div class="row chart-meta"><span>${escape(data.metric)} · mm · lower is better</span><strong>${escape(comparison)}</strong></div>
  <svg class="chart" viewBox="0 0 ${chartWidth} 245" role="img" aria-label="Error trend by night, millimeters">
    ${ticks.map(t=>`<line class="grid-line" x1="${left}" x2="${right}" y1="${y(t)}" y2="${y(t)}"/><text x="${left-7}" y="${y(t)+4}" text-anchor="end">${t.toFixed(1)}</text>`).join("")}
    ${labels.map(d=>`<text x="${x(d)}" y="237" text-anchor="middle">${escape(d.slice(5))}</text>`).join("")}
    ${adoptions.map(d=>`<line class="adoption" x1="${x(d)}" x2="${x(d)}" y1="${top}" y2="${bottom}"/><text x="${x(d)}" y="18" text-anchor="middle">▲<title>Model adopted ${escape(d)}</title></text>`).join("")}
    ${[...changeLabels].map(d=>`<line class="adoption" x1="${x(d)}" x2="${x(d)}" y1="${top}" y2="${bottom}"/><text x="${x(d)}" y="28" text-anchor="${x(d)>right-65?"end":"start"}">new baseline</text>`).join("")}
    ${paths.join("")}
    ${points.filter(p=>finite(p.objective)).map(p=>`<circle cx="${x(p.date)}" cy="${y(p.objective*1000)}" r="4" class="objective-dot"><title>Signed exploration improvement</title></circle>`).join("")}
    ${field.map(p=>`<circle cx="${x(p.date)}" cy="${y(p.value_mm)}" r="4" class="field-dot"><title>Field: ${escape(p.result)}</title></circle>`).join("")}
  </svg><div class="chart-key"><span>– – Baseline</span><span>━ Best candidate</span><span>○ Objective Δ</span><span>● Field result</span><span>▲ Model adopted</span>${showNoise ? "<span>A/A noise band</span>" : ""}</div>`;
}
function realComparison() {
  const value = data.comparison;
  const sets = [...value.real.map(segment=>({...segment,real:true})), ...value.sim.map(segment=>({...segment,real:false}))];
  const all = sets.flatMap(row=>row.points);
  let chart = "";
  if (all.length) {
    const width=510, height=181;
    const axes = [0,1].map(index=>{
      const numbers = all.map(point=>point[index]);
      return [Math.min(-1,...numbers),Math.max(1,...numbers)];
    });
    const [ax,ay] = axes;
    const scaleX=(width-68)/(ax[1]-ax[0]), scaleY=(height-49)/(ay[1]-ay[0]);
    const x = v => width/2 + (v-(ax[0]+ax[1])/2)*scaleX;
    const y = v => height/2 - (v-(ay[0]+ay[1])/2)*scaleY;
    chart = `<svg viewBox="0 0 ${width} ${height}" class="chart" role="img" aria-label="Start-body x-y path in millimetres">
      <line class="grid-line" x1="${x(0)}" x2="${x(0)}" y1="6" y2="${height-16}"/>
      <line class="grid-line" x1="15" x2="${width-15}" y1="${y(0)}" y2="${y(0)}"/>
      ${sets.map(({points,real,terminal})=>{
        const [a,b,yaw] = points.at(-1), endX=x(a),endY=y(b),angle=yaw*Math.PI/180;
        const css=real?"real-line":"candidate-line", dot=real?"baseline-dot":"candidate-dot";
        const end = [endX+10*Math.cos(angle),endY-10*Math.sin(angle)];
        const wing = offset => [end[0]-4*Math.cos(angle+offset),end[1]+4*Math.sin(angle+offset)];
        return `<path class="${css}" d="${pathOf(points.map(p=>[x(p[0]),y(p[1])]))}"/>
          ${terminal ? `<circle class="${dot}" cx="${endX}" cy="${endY}" r="2.5"/>
          <path class="${css}" d="${pathOf([[endX,endY],end,wing(.55)])} ${pathOf([end,wing(-.55)])}"/>` : ""}`;
      }).join("")}<text x="12" y="13">y · mm</text><text x="${width-52}" y="${height-6}">x · mm</text>
      <text x="34" y="${height-6}">${fmt(ax[0],"",0)}</text><text x="${width-52}" y="${height-20}" text-anchor="end">${fmt(ax[1],"",0)}</text>
      <text x="5" y="${y(ay[1])}">${fmt(ay[1],"",0)}</text><text x="5" y="${y(ay[0])}">${fmt(ay[0],"",0)}</text>
    </svg><div class="chart-key"><span>━ Real</span><span class="blue">━ Sim</span></div>`;
  }
  const hasErrors = Object.values(value.errors).some(row=>finite(row.value));
  const bars = hasErrors ? `<svg viewBox="0 0 263 142" class="chart" role="img" aria-label="Endpoint error versus thresholds">
    ${Object.entries(value.errors).map(([axis,row],index)=>{
      const line=25+index*43, raw=Math.abs(row.value), span=Math.max(row.limit*2,raw);
      const mark=55+110*row.limit/span;
      return `<text x="4" y="${line+4}">${axis}</text><line class="grid-line" x1="55" x2="165" y1="${line}" y2="${line}"/>
      ${finite(row.value)?`<rect class="${raw>row.limit?"over-limit":"candidate-dot"}" x="55" y="${line-4}" width="${110*raw/span}" height="8"/>`:""}
      <line class="threshold-line" x1="${mark}" x2="${mark}" y1="${line-10}" y2="${line+10}"/>
      <text x="176" y="${line+4}">${fmt(row.value,axis==="yaw"?"°":"mm")}</text>`;
    }).join("")}</svg>` : "";
  return chart || bars ? `<div class="comparison">${chart ? `<div>${chart}</div>` : ""}${bars}</div>` : empty("No comparable recorded runs.");
}
function nightTab() {
  const curve = task === "curve_tracking";
  const plan = data.plan.task_id === task ? data.plan : {...data.plan, model_ver:null, fw_ver:null, search_engine:curve?"fixed":"optuna"};
  const budget = Math.min(6, Math.max(1, plan.duration_minutes/60));
  const current = data.model.status === "resolved";
  const useCurrent = plan.model_ver && plan.model_ver !== "nominal";
  return `<div class="stack"><h1>Night</h1>${panel("Tonight", `<form id="night-form">
    ${curve && plan.search_engine==="robust" ? `<p><strong>2 m/s control comparison</strong><br>Optuna screens controller settings on the Dec 13 chassis. Paired validation includes mirrored routes, grip, load and delays. No hardware changes.</p>` : ""}
    ${curve && data.field_alignment ? `<p><strong>${escape(plan.field_alignment_on)} · Field alignment</strong><br>
    Use the Dec 13 chassis logs, drive cbc11e52 and Optuna for this night. Sol 6.2 reviews progress and Astra 6.3 diagnoses failures.
    The regular settings below resume the following night.</p>
    <label class="skip"><input name="alignment" type="checkbox" checked> Keep this one-night comparison</label>` : ""}
    <div class="form-grid">
      <label><span>Task</span><select name="task_id"><option value="${escape(task)}">${escape(data.title)}</option></select></label>
      <label><span>Model</span><select name="model_ver"><option value="nominal"${useCurrent ? "" : " selected"}>Nominal</option><option value="current"${useCurrent ? " selected" : ""}${current ? "" : " disabled"}>Current</option></select></label>
      <label><span>Budget · <output id="budget-value" for="night-budget">${budget} h</output></span>
        <input aria-label="Budget in hours" id="night-budget" name="budget" type="range" min="1" max="6" step="0.25" value="${budget}"></label>
    </div>
    <label class="skip"><input name="skip" type="checkbox"${plan.enabled && plan.task_id===task ? "" : " checked"}> Skip tonight</label>
    <details class="form-details"><summary>Details</summary>
      <div class="form-grid"><label><span>Search engine</span><select name="search_engine"><option value="optuna">Optuna</option>${curve ? `<option value="robust"${plan.search_engine==="robust"?" selected":""}>2 m/s · Robust control</option><option value="fixed"${plan.search_engine==="fixed"?" selected":""}>F405 · Current / #176 / #177</option>` : `<option value="llm"${plan.search_engine==="llm"?" selected":""}>LLM</option>`}</select></label>
      <label><span>Firmware version</span><input name="fw_ver" maxlength="120" value="${escape(plan.fw_ver)}"></label></div></details>
    <div class="row"><button type="submit" class="button primary">Save plan</button>
    <p id="night-status" role="status" class="muted">${data.next_freeze ? "Applies from next freeze" : ""}</p></div>
  </form>`)}
  ${panel("Last night",lastNight())}${detail(nightDetails())}</div>`;
}
function fieldTab() {
  if (!data.candidate) return `<div class="stack"><h1>Field</h1>${empty("No validated candidate yet.")}</div>`;
  const candidate = data.candidate;
  const direction = candidate.parameters.direction || candidate.choice.split("/")[0];
  const label = direction === "reverse" || direction === "backward" ? "Backward" : "Forward";
  const gain = candidate.parameters.lateral_gain_deg_per_m ?? Number(candidate.choice.split("/")[1]);
  const rows = data.field.map(row=>[row.created.slice(0,10), row.choice, row.evaluation_mode === "field_localization" ? "Localization" : "U-platform",
    title(row.result), row.control_version_verified ? "Verified" : "Unrecorded"]);
  const eligible = data.series.filter(row=>row.completed && (row.condition.direction === "backward" ? "reverse":row.condition.direction) === (direction === "backward" ? "reverse" : direction));
  const latest = data.field[0];
  return `<div class="stack"><h1>Field</h1>${panel("Night candidate",`
    <p><strong>${label} · lateral gain ${fmt(gain,"°/m",0)}</strong> · ${escape(candidate.night)}</p>
    <ol><li>Run an outbound-and-return capture on the U-platform.</li>
    <li>For a mapped field, record the localization trace and its reference.</li>
    <li>Select the saved series to score the logs.</li></ol>
    <a class="button" href="/motion/?return=${encodeURIComponent(href("field"))}">Record real runs</a>`)}
    ${panel("Attach recorded logs",`<form id="field-form"><div class="row">
      <label><span>Recorded series</span><select name="series_id" required><option value="">Choose series</option>
      ${eligible.map(row=>`<option value="${escape(row.id)}">${escape(row.created?.slice(0,16).replace("T"," "))} · ${row.completed} recorded · ${escape(row.id.slice(0,8))}</option>`).join("")}
      </select></label><button class="button primary" type="submit"${eligible.length?"":" disabled"}>Attach and evaluate</button></div>
      </form><p id="field-status" role="status" class="muted"></p>`)}
    ${panel("Field checks", rows.length ? table(["Date","Candidate","Mode","Result","Control version"],rows) : empty("No field checks recorded."))}
    ${latest ? panel("Latest measurements",table(["Measurement","Measured","Limit"],Object.entries(latest.measured).map(([key,value])=>[
      key.replaceAll("_"," "),fmt(value,"",2),fmt(latest.thresholds?.[key],"",2)
    ]))) : ""}</div>`;
}

async function load() {
  const {tasks} = await api("/api/tasks");
  if (location.pathname === "/") {
    content.innerHTML = taskHome(tasks);
  } else {
    data = await api("/api/loop?task="+encodeURIComponent(task));
    const picker = document.querySelector("#task-picker");
    picker.hidden = false;
    document.querySelector("#task-select").innerHTML = tasks.map(item=>`<option value="${escape(item.task)}"${item.task === task ? " selected" : ""}>${escape(item.title)}</option>`).join("");
    const nav = document.querySelector("#tabs");
    nav.hidden = false;
    const prompts = document.querySelector("#prompt-controls");
    prompts.hidden = false;
    prompts.innerHTML = `<button class="button" type="button" data-prompt="auto">Copy Prompt for AI</button>
    <details class="menu"><summary aria-label="Prompt templates">▾</summary><div class="menu-items">
    ${["stuck","refit","tonight","field","new_task","error"].map(kind=>`<button type="button" data-prompt="${kind}">${escape(title(kind.replace("_"," ")))}</button>`).join("")}</div></details>`;
    nav.innerHTML = tabs.map(view=>`<a href="${href(view)}"${view === tab ? ' aria-current="page"' : ""}>${title(view)}</a>`).join("");
    content.innerHTML = data.enabled ? ({overview, real:realTab, sim:simTab, night:nightTab, field:fieldTab})[tab]() :
      `<div class="stack"><h1>${escape(data.title)}</h1>${empty("Coming soon")}</div>`;
  }
  content.setAttribute("aria-busy","false");
}

document.querySelector("#task-select").addEventListener("change",event=>{ location.href = href("overview", event.target.value); });

content.addEventListener("click", async event=>{
  const button = event.target.closest("[data-model]");
  if (!button || !data?.enabled) return;
  const output = document.querySelector("#sim-status");
  const routes = {adopt:"adopt-model",propose:"propose",nightly:"nightly"};
  const payload = {id:button.dataset.series};
  if (button.dataset.model === "nightly") Object.assign(payload,{choice:"contact_045",now:true});
  button.disabled = true;
  try {
    await api("/motion/"+routes[button.dataset.model],payload);
    if (button.dataset.model === "adopt") await load();
    else output.textContent = "Requested. Results will appear after the comparison.";
  } catch (error) { output.textContent = error.message; }
  finally { button.disabled = false; }
});

content.addEventListener("input",event=>{
  if (event.target.id === "night-budget") document.querySelector("#budget-value").textContent=event.target.value+" h";
});
content.addEventListener("submit",async event=>{
  if (event.target.id === "field-form") {
    event.preventDefault();
    const output = document.querySelector("#field-status");
    const button = event.target.querySelector("[type=submit]");
    button.disabled = true;
    try {
      const result = await api("/api/field-check",{task,series_id:new FormData(event.target).get("series_id")});
      await load();
      document.querySelector("#field-status").textContent = result.result === "pass" ? "Field check passed." : "Field check rejected.";
    } catch (error) { output.textContent = error.message; }
    finally { button.disabled = false; }
    return;
  }
  if (event.target.id !== "night-form") return;
  event.preventDefault();
  const form = new FormData(event.target);
  const output = document.querySelector("#night-status");
  const button = event.target.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const {next_freeze} = await api("/api/night-plan",{
      ...(form.has("alignment") && form.get("search_engine")==="fixed" ? {field_alignment_on:data.plan.field_alignment_on} : {}),
      ...(form.get("search_engine")==="robust" && data.plan.fixed_upper_deg_mm ? {fixed_upper_deg_mm:data.plan.fixed_upper_deg_mm} : {}),
      ...(form.get("search_engine")==="robust" && data.plan.gyro_hz ? {gyro_hz:data.plan.gyro_hz} : {}),
      schema_version:1, task_id:form.get("task_id"), model_ver:form.get("model_ver"),
      duration_minutes:Math.round(Number(form.get("budget"))*60), enabled:!form.has("skip"),
      search_engine:form.get("search_engine"), fw_ver:form.get("fw_ver").trim() || null
    });
    output.textContent=next_freeze?"Saved · Applies from next freeze":"Plan saved";
  } catch (error) { output.textContent=error.message; }
  finally { button.disabled=false; }
});

const promptDialog = document.querySelector("#prompt-dialog");
document.querySelector("#close-prompt").addEventListener("click",()=>{
  if (typeof promptDialog.close === "function") promptDialog.close();
  else promptDialog.removeAttribute("open");
});
async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(text); return true; } catch (_) {}
  }
  const field = document.createElement("textarea");
  field.value = text;
  field.className = "clipboard-buffer";
  field.setAttribute("readonly","");
  document.body.append(field);
  field.select();
  try { return document.execCommand("copy"); }
  catch (_) { return false; }
  finally { field.remove(); }
}
document.addEventListener("click",async event=>{
  const button=event.target.closest("[data-prompt]");
  if (!button || !data) return;
  const menu=button.closest("details");
  if (menu) menu.open=false;
  const status=document.querySelector("#prompt-status");
  const preview=document.querySelector("#prompt-preview");
  preview.value="";
  status.textContent="Preparing prompt…";
  button.disabled=true;
  try {
    const response=await api("/api/prompt?task="+encodeURIComponent(task)+"&kind="+encodeURIComponent(button.dataset.prompt));
    const copied=await copyText(response.text);
    preview.value=response.text;
    status.textContent=copied?`Copied · ${(response.bytes/1024).toFixed(1)} KB`:"Select and copy the preview.";
  } catch(error) { status.textContent=error.message; }
  finally {
    if (!promptDialog.open) {
      if (typeof promptDialog.showModal==="function") promptDialog.showModal();
      else promptDialog.setAttribute("open","");
    }
    button.disabled=false;
  }
});

load().catch(error=>{
  content.setAttribute("aria-busy","false");
  content.textContent = error.message;
});
