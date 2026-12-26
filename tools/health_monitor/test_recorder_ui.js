// DOM contract test run by test_flight_recorder.py. No browser, timers or network.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function element() {
  const classes = new Set();
  return {
    style: {setProperty(k,v) { this[k]=v; }}, children: [], textContent: "", html: null,
    firstElementChild: {firstElementChild:{setAttribute() {}}},
    addEventListener() {},
    setAttribute(name, value) { this[name]=value; },
    classList: {
      add: name => classes.add(name), remove: name => classes.delete(name),
      contains: name => classes.has(name), toggle() {},
    },
    get innerHTML() {
      return this.html ?? String(this.textContent).replaceAll("&","&amp;")
        .replaceAll("<","&lt;").replaceAll(">","&gt;");
    },
    set innerHTML(v) { this.html = v; },
    append(child) { this.children.push(child); },
    prepend(child) { this.children.unshift(child); },
    replaceChildren(...children) { this.children = children; this.textContent = ""; this.html = null; },
    getContext() { return {clearRect() {}, fillText() {}}; },
    parentElement: {style:{}, firstElementChild:{}}, previousElementSibling:{},
  };
}

const elements = new Map();
const get = id => {
  if (!elements.has(id)) elements.set(id,element());
  return elements.get(id);
};
const document = {body:element(), getElementById:get, createElement:element,
  querySelectorAll:()=>[], addEventListener() {}};
const context = vm.createContext({
  document, performance, fetch:()=>new Promise(()=>{}),
  AbortSignal:{timeout() {}}, ResizeObserver:class { observe() {} },
  requestAnimationFrame() {}, setTimeout() {}, setInterval() {},
  sample: JSON.parse(fs.readFileSync(0,"utf8")),
});
const html = fs.readFileSync("index.html","utf8");
vm.runInContext(fs.readFileSync("traces.js","utf8"),context);
vm.runInContext(fs.readFileSync("flight.js","utf8"),context);
vm.runInContext(html.split("<script>")[1].split("</script>")[0],context);
vm.runInContext("render(sample)",context);

assert.match(get("timeWarning").textContent,/末尾欠損/);
assert.equal(get("clock").textContent,"00:01.000");
assert.equal(get("end").textContent,"00:02.000");
assert.equal(get("seek")["aria-valuetext"],"00:01.000");
assert.equal(get("whyLine").hidden,false);
assert.equal(get("stageButton").className,"alarm");
assert.equal(get("readZ").textContent,"100.0 mm");
assert.equal(get("readTheta").textContent,"未計測");
assert.equal(get("moduleReadings").children.length,3);
assert.match(get("armText").textContent,/θ 未計測/);
assert.match(get("upper").textContent,/theta_rad 未計測/);
assert.equal(get("armText").style.color,"#92a7bc");
assert.match(get("canTableBody").innerHTML,/&lt;em&gt;/);
assert.doesNotMatch(get("canTableBody").innerHTML,/<em>/);
assert.ok(get("blockers").children.length);
assert.equal(get("whyStage").textContent,"FAULT");

vm.runInContext("recorder.disconnect()",context);
assert.equal(get("whyStage").textContent,"状態不明");
assert.equal(get("whyRequest").textContent,"—");
assert.equal(get("whyReason").textContent,"監視通信が途絶");
assert.equal(get("blockers").children.length,0);
assert.equal(get("badges").children.length,0);
assert.equal(get("padText").textContent,"");
assert.equal(get("op").textContent,"");
assert.equal(get("scrub").hidden,true);
assert.equal(get("cadView").hidden,true);
assert.equal(get("bearings").hidden,true);
assert.equal(get("clock").textContent,"");
assert.equal(get("readZ").textContent,"");
assert.equal(get("posX").textContent,"");
assert.ok(document.body.classList.contains("sourceLost"));
vm.runInContext("render(sample)",context);
assert.equal(get("whyStage").textContent,"FAULT");
assert.ok(!document.body.classList.contains("sourceLost"));

// Hold the first POST in flight so all following inputs precede the reply.
async function queuedSteps() {
  const sent=[],continuations=[];
  context.fetch=(_url,options)=>{
    const body=JSON.parse(options.body);
    sent.push(body.time_s);
    return new Promise(resolve=>{
      continuations.push(()=>resolve({ok:true,json:async()=>({...context.sample.replay,id:body.id,time_s:body.time_s})}));
    });
  };
  const first=get("nextFrame").onclick();
  get("nextFrame").onclick();
  get("seek").onkeydown({key:"ArrowRight",preventDefault(){}});
  assert.equal(sent.length,1);
  continuations.shift()();
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(Math.abs(sent[1]-1.3)<1e-8);
  continuations.shift()();
  await first;
  const backward=get("prevFrame").onclick();
  assert.ok(Math.abs(sent[2]-1.2)<1e-8);
  for(let i=0;i<17;i++)get("prevFrame").onclick();
  continuations.shift()();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(sent[3],0);
  continuations.shift()();
  await backward;
}
queuedSteps().catch(e=>{console.error(e);process.exitCode=1;});
