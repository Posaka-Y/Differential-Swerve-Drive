// Directly run the shipped offline HTML's ranking code with no DOM or network.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const html=fs.readFileSync(path.join(__dirname,"opponent.html"),"utf8");
const source=html.split("// BEGIN ADVISOR")[1].split("// END ADVISOR")[0];
const kinds=html.match(/const kinds=(\[.*?\]);/)[1];
const impl=vm.runInNewContext('const kinds='+kinds+';'+source+'\n({observations,suggest,gateSeconds,liftSeconds,earlyLift,checkSeconds,setupFrom,setupText,remaining,defaultSetup,kinds})');
const fixture=JSON.parse(fs.readFileSync(path.resolve(__dirname,"../../output/sim-review/match-20261226/advisor-times.json"),"utf8"));
assert.equal(JSON.stringify(impl.gateSeconds),JSON.stringify(fixture.budget));
assert.equal(JSON.stringify(impl.liftSeconds),JSON.stringify(fixture.retake_lift));
assert.equal(JSON.stringify(impl.earlyLift),JSON.stringify(fixture.early_lift));
assert.equal(impl.checkSeconds,fixture.shift);
const now=200000;
const note=(lane,kind,detail="",at=now-1000)=>({lane,kind,at,detail});
const front=(i,v)=>note(i,"かご位置",v);
const state=(...notes)=>impl.observations(notes);
const decide=(...notes)=>impl.suggest(state(...notes),now);
const mode=(...notes)=>decide(...notes).mode;
const setup=(v)=>note(0,"自機設定",v);
const red=setup("0,0,2,-1,0"),blue=setup("1,0,2,-1,0");
assert.equal(mode(),"T3 確認");assert.equal(mode(blue),"T2 確認");
assert.equal(mode(note(3,"搭載")),"T4 確認");
const guess=note(3,"狙ってる");
assert.equal(mode(guess),"T4 確認");
assert.equal(state(guess).lanes[2].phase,null);
assert.equal(mode(guess,note(0,"狙い解除")),"T3 確認");
assert.equal(mode(guess,note(1,"進入")),"T3 確認");
assert.equal(mode(guess,note(2,"搭載")),"T3 確認");
assert.equal(mode(guess,note(0,"失敗","球回収")),"T4 確認");
assert.equal(mode(guess,note(2,"狙ってる")),"T3 確認");
assert.equal(mode(note(3,"狙ってる","",now-10000)),"T3 確認");
assert.equal(mode(note(3,"狙ってる","",now-9999)),"T4 確認");
assert.equal(mode(note(3,"狙ってる","",now+1)),"T3 確認");
assert.equal(mode(note(3,"退出"),front(3,"相手得点"),guess),"T3 奪還");
assert.equal(mode(guess,note(1,"進入"),note(2,"搭載"),note(4,"不明")),"T3 確認");
assert.equal(mode(setup("0,7,1,25,0"),guess),"T3 作業中");
const own=[red,front(2,"相手得点"),note(2,"退出")];
assert.equal(mode(...own),"T2 奪還");
assert.equal(mode(...own,note(2,"不明")),"T3 確認");
assert.equal(mode(...own,note(2,"搭載"),note(2,"退出")),"T2 確認");
assert.equal(mode(note(2,"退出")),"T2 確認");
assert.equal(mode(setup("0,0,0,180,0")),"権利なし");
assert.equal(mode(setup("0,8,0,10,0"),note(4,"搭載")),"T4 退出優先");
assert.equal(mode(setup("0,1,1,3,199999")),"時間終了");
assert.equal(mode(red,note(2,"搭載"),note(0,"失敗","フロント搭載")),"T3 確認");
assert.equal(mode(...[1,2,3,4].map(id=>note(id,"退出中"))),"保留");
assert.equal(mode(...[1,2,3,4].map(id=>front(id,"自分得点"))),"4列確保");
assert.equal(mode(front(3,"途中")),"T4 確認");
assert.equal(mode(...own,setup("0,2,1,15,0")),"T2 持上げ");
assert.equal(mode(...own,setup("0,2,-1,15,0")),"権利確認");
assert.equal(mode(...own,setup("0,2,1,6,0")),"見送り");
assert.equal(decide(...own,setup("0,2,1,8,0")).reason,"時間勝負・好条件のみ");
assert.equal(decide(...own,setup("0,2,1,9,0")).reason,"終了時の搭載狙い");
assert.equal(mode(...own,setup("0,2,1,9,0")),"T2 持上げ");
assert.equal(mode(...own,setup("0,2,1,15,0"),note(2,"かごずれ","方向不明")),"見送り");
assert.equal(mode(...own,setup("0,2,1,15,0"),note(2,"退出中")),"見送り");
assert.equal(mode(...own,setup("0,2,1,16,0")),"T2 奪還");
assert.equal(mode(...own,setup("0,2,1,16,0"),note(2,"かごずれ","第4側")),"見送り");
assert.equal(mode(...own,note(2,"かごずれ","第4側"),note(2,"かごずれ","定位置")),"T2 奪還");
assert.equal(mode(front(3,"中央"),note(3,"退出","",now-15000)),"T3 設置");
assert.equal(mode(front(3,"中央"),note(3,"退出","",now-15001)),"T3 確認");
assert.equal(mode(front(3,"中央"),note(3,"退出","",now+1)),"T3 確認");
for(const key of ["1,9,1,90,0","0,0,16,51,0","9,0,1,90,0","0,1,1,181,0","0,0,1,-1,1"])assert.equal(impl.setupFrom(key),null);
function caption(d) {
 return d.mode+"　"+d.reason+(d.ranked.length?"　約"+d.ranked[0].seconds+"秒":"")+(d.ranked.length>1?"　次点 T"+d.ranked[1].id:"");
}
let rand=6860000;
function draw(n){rand=(Math.imul(rand,1664525)+1013904223)>>>0;return Math.floor(rand/4294967296*n)}
const input=[],expected=[];
for(let i=0;i<12000;i++) {
 const t=state(),s=t.setup;
 s.side=draw(2);s.place=draw(12)<10?draw(5):5+draw(4);
 s.credits=draw(6)-1;s.seconds=draw(2)?draw(68):-1;
 if(s.seconds>0&&draw(2))s.end=now+draw(s.seconds*1000+3000)-1500;
 const raw=[impl.setupText(s)];
 for(const l of t.lanes){
   const phase=[-1,0,1,2,3,4,5,5,5,6][draw(10)];
   l.phase=impl.kinds[phase]||null;l.at=now-[0,1000,15000,15001,46000,-100][draw(6)];
   l.front=draw(5);l.shift=draw(4)?"":"第1側";
   raw.push(phase,l.at,l.front,+!!l.shift);
 }
 const aim=draw(5),at=now-[1,5000,9999,10000,-1][draw(5)];
 t.intent=aim?{lane:aim,at}:null;
 raw.push(aim,at);
 const d=impl.suggest(t,now);
 const noAim=impl.suggest({...t,intent:null},now);
 const available=v=>v.ranked.map(c=>[c.id,c.seconds,c.tier,c.label]).sort((a,b)=>a[0]-b[0]);
 assert.deepEqual(available(d),available(noAim));
 for(const c of d.ranked){
   const l=t.lanes[c.id-1];
   assert.ok(l.phase===null||l.phase==="退出");assert.ok(l.front!==3&&l.front!==4);
   assert.ok(d.rem<0||c.seconds<=d.rem);
   if(!c.check)assert.ok(l.phase==="退出"&&l.at<=now&&l.at>=now-15000&&[1,2].includes(l.front)&&!l.shift);
 }
 const inverse={lanes:[...t.lanes].reverse(),intent:aim?{lane:5-aim,at}:null,setup:{...s,side:1-s.side,place:s.place>4?13-s.place:s.place?5-s.place:0}};
 assert.deepEqual(impl.suggest(inverse,now).ranked.map(c=>c.id),d.ranked.map(c=>5-c.id));
 input.push(raw.join(" "));expected.push([caption(d),d.rem,...d.explain,...d.ranked.map(c=>c.id)].join("|"));
}
if(process.argv[2]){
 const j=spawnSync("java",["-ea","-cp",process.argv[2],"org.dsd.monitor.LaneAdvisorTest","--parity"],
  {input:input.join("\n")+"\n",encoding:"utf8",maxBuffer:20*1024*1024});
 assert.equal(j.status,0,j.stderr);
 const actual=j.stdout.trimEnd().split(/\r?\n/);
 assert.equal(actual.length,expected.length);
 expected.forEach((str,i)=>assert.equal(actual[i],str,input[i]));
}
console.log("Advisor edge checks and",input.length,"mirror cases passed.",process.argv[2]?"Android parity passed.":"");
