// Read the actual portable application without a browser. Optional JVM parity
// includes boundary values and diagonal/cross-lane motions in logical pixels.
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {spawnSync}=require("node:child_process");
const html=fs.readFileSync(path.join(__dirname,"opponent.html"),"utf8");
const block=name=>html.split("// BEGIN "+name)[1].split("// END "+name)[0];
const logic=vm.runInNewContext("const kinds="+html.match(/const kinds=(\[.*?\]);/)[1]+";"+
  block("ADVISOR")+"\n"+block("BASKET INPUT")+"\n({dockFor,frontFor,frontLabel,observations,landing,deviated,dockX})");
const {dockFor,frontFor,frontLabel,observations,landing,deviated,dockX}=logic;
const position=(detail,lane=1)=>({kind:"かご位置",lane,detail});
const self=side=>({kind:"自機設定",lane:0,detail:side+",0,2,52,0"});
for(const side of [0,1]){
  for(let dock=0;dock<3;dock++){
    const front=frontFor(dock,side),spot=frontLabel(front,side);
    assert.equal(spot,["赤陣","中央","青陣"][dock]);
    assert.equal(dockFor(front,side),dock);
    for(const notes of [[self(side),position(spot)],[position(spot),self(side)]]){
      const st=observations(notes);
      assert.equal(st.lanes[0].front,front);
      assert.equal(st.setup.credits,2);
      assert.equal(st.lanes[0].phase,null);
    }
    for(const width of [206,236,310,400,609,740,930,1440]){
      for(let next=0;next<3;next++){
        if(next!==dock)assert.equal(landing(dock,(dockX(next)-dockX(dock))*width,4,width),next);
      }
    }
  }
  assert.equal(observations([position("相手得点"),self(side)]).lanes[0].front,2);
  assert.equal(observations([position("自分得点"),self(side)]).lanes[0].front,3);
}
for(const kind of ["搭載","不明"])assert.equal(observations([position("赤陣"),{lane:1,kind}]).lanes[0].front,0);
assert.equal(landing(1,28,3,220),-1);
assert.equal(landing(0,342,0,600),-1);
assert.equal(landing(2,-342,0,600),-1);
assert.ok(deviated(40,24,46,47));
assert.ok(deviated(8,15,60,45));
assert.ok(!deviated(90,12,60,42));
const rows=[],expected=[];
for(const w of [225,240,290,386,500,600,720,840,1200,1470]){
  for(const h of [44,54,112,180])for(const f of [0,1,2]){
    for(const d of [0,7,15,33,37,38,55,87,88,90,w*.38,w*.38*1.38,w*.38*1.5,w*.38*1.64,.76*w]){
      for(const y of [0,7,12,14,25,37,h/2,h/2+1])for(const sign of [-1,1]){
        const dx=sign*d;
        const a=landing(f,dx,y,w);
        assert.equal(landing(2-f,-dx,y,w),a<0?a:2-a);
        if(d<38)assert.equal(a,-1);
        rows.push([f,dx,y,w,h].join(" "));
        expected.push(a+" "+deviated(dx,y,h,h/2+y));
      }
    }
  }
}
if(process.argv[2]){
 const run=spawnSync("java",["-ea","-cp",process.argv[2],"org.dsd.monitor.BasketSwipeTest","--parity"],
   {input:rows.join("\n")+"\n",encoding:"utf8",maxBuffer:10*1024*1024});
 assert.equal(run.status,0,run.stderr);
 const actual=run.stdout.trimEnd().split(/\r?\n/);
 assert.equal(actual.length,expected.length);
 for(const [i,line]of expected.entries())assert.equal(actual[i],line,rows[i]);
}
console.log("Basket",rows.length,"mirrored motions OK.",process.argv[2]?"Android parity OK.":"");
