/* Local Canvas 2D perspective renderer. Metres, REP-103, Z up. */
"use strict";
const FlightMath = (() => {
  const turn = ([x,y,z=0], [a,b,yaw]) =>
    [a+x*Math.cos(yaw)-y*Math.sin(yaw), b+x*Math.sin(yaw)+y*Math.cos(yaw), z];
  function relative(pose,odom,world) {
    const [x,y] = turn([pose[0]-odom[0],pose[1]-odom[1]],[0,0,-odom[2]]);
    return [...turn([x,y],world).slice(0,2),world[2]+pose[2]-odom[2]];
  }
  function project(target,az,el,d,w,h) {
    const ca=Math.cos(az), sa=Math.sin(az), ce=Math.cos(el), se=Math.sin(el);
    return ([x,y,z])=>{
      x-=target[0]; y-=target[1]; z-=target[2];
      const along=ca*x+sa*y, depth=d+ce*along-se*z, f=Math.min(h*1.15,w*.92)/Math.max(.03,depth);
      return [w/2+(sa*x-ca*y)*f,h*.54-(se*along+ce*z)*f,depth];
    };
  }
  return {turn,relative,project};
})();
if (typeof module!=="undefined") module.exports=FlightMath;

function mountRecorder($,post) {
  const {turn,relative,project}=FlightMath, pi=Math.PI;
  const canvas=$("perspective"), ctx=canvas.getContext("2d");
  const teal="#56e1cf", amber="#ffc269", purple="#d5a1ff", gray="#92a7bc", red="#ff847d";
  let model, data, field, frozen=false, drag, wide=false, dirty=true, seen=0;
  let az=1.03, el=.56, dist=1.19, loadedId=null, seekBusy=false, nextSeek=null;
  let timeline;
  const fmt=(x,n=1)=>Number.isFinite(x)?x.toFixed(n):"—";
  const flag=x=>x==null?"?":x?"ON":"OFF";
  const age=x=>x==null?"未観測":x+" ms";
  const clamp=(x,l,h)=>Math.min(h,Math.max(l,x));
  const text=(id,v)=>{$(id).textContent=v;};
  const add=(a,b)=>a.map((x,i)=>x+b[i]);
  const axis=(a,b)=>a.map((x,i)=>x*b);
  const unit=(a,b)=>{const d=b.map((x,i)=>x-a[i]);return axis(d,1/(Math.hypot(...d)||1));};
  const cross=([a,b,c],[x,y,z])=>[b*z-c*y,c*x-a*z,a*y-b*x];
  const ring=(n,fn)=>Array.from({length:n},(_,i)=>fn(2*pi*i/n,i));
  const pill=(label,color)=>{
    const row=document.createElement("span");
    row.style.color=color; row.textContent=label; $("badges").append(row);
  };
  fetch("/api/model").then(r=>r.json()).then(m=>{model=m;dirty=true;})
    .catch(()=>text("recError","機体定数を取得できません"));
  new ResizeObserver(()=>{dirty=true;}).observe(canvas);
  const zoom=k=>{dist=clamp(dist*k,.55,24);dirty=true;};
  $("closer").onclick=()=>zoom(.8);
  $("farther").onclick=()=>zoom(1.25);
  for (const id of ["wide","follow"]) $(id).onclick=()=>{
    wide=id==="wide";
    az=wide?pi/2:1.03; el=wide?1.27:.56; dist=wide?11.4:1.19;
    $("wide").classList.toggle("active",wide); $("follow").classList.toggle("active",!wide);
    dirty=true;
  };
  for (const id of ["ghost","cloud"]) $(id).onchange=()=>{dirty=true;};
  canvas.onwheel=e=>{e.preventDefault();zoom(Math.exp(.001*e.deltaY));};
  canvas.onpointerdown=e=>{drag=e;canvas.setPointerCapture(e.pointerId);};
  canvas.onlostpointercapture=()=>{drag=null;};
  const orbit=(x,y)=>{az+=x;el=clamp(el+y,.12,1.55);dirty=true;};
  canvas.onpointermove=e=>{
    if (drag && e.pointerId===drag.pointerId) {
      orbit((drag.clientX-e.clientX)*.009,(e.clientY-drag.clientY)*.009);drag=e;
    }
  };
  canvas.onkeydown=e=>{
    const d={ArrowLeft:[-.1,0],ArrowRight:[.1,0],ArrowDown:[0,-.1],ArrowUp:[0,.1]}[e.key];
    if (d) {e.preventDefault();orbit(...d);}
  };

  function draw(now) {
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if (!w || !h) return;
    const scale=Math.min(2,window.devicePixelRatio||1);
    if(canvas.width!==Math.round(w*scale)||canvas.height!==Math.round(h*scale)) {
      canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
    }
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,w,h);
    const f=data.flight,p=f.poses, odom=p.odom.fresh?p.odom.pose:null;
    const live=field?.localization_pose;
    const map=p.map_pose.fresh?p.map_pose.pose:live?[live.x,live.y,live.yaw_deg*pi/180]:null;
    const localized=map && f.localization.full;
    const home=[model.field.width/2,model.field.height/2,0];
    const local=odom||(p.raw_pose.fresh?p.raw_pose.pose:null);
    const body=localized?map:local?[home[0]+local[0],home[1]+local[1],local[2]]:home;
    const projection=project(wide?home:[body[0],body[1],.19],az,el,dist,w,h);
    function path(pts,fill,stroke,width=1) {
      ctx.beginPath();
      pts.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
      if(fill){ctx.closePath();ctx.fillStyle=fill;ctx.fill();}
      if(stroke){ctx.lineWidth=width;ctx.strokeStyle=stroke;ctx.stroke();}
    }
    function line(a,b,color,width=1){
      const A=projection(a),B=projection(b);
      if (A[2]>.03||B[2]>.03) path([A,B],null,color,width);
    }
    function label(pt,str,color) {
      const [x,y,d]=projection(pt);
      if(d<.03) return;
      ctx.font="bold 11px monospace"; ctx.textAlign="center";
      const dx=ctx.measureText(str).width/2+5;
      ctx.fillStyle="#08121ef0";ctx.fillRect(x-dx,y-11,2*dx,17);
      ctx.fillStyle=color;ctx.fillText(str,x,y+1);
    }
    const faces=[];
    function face(points,color,edge) {
      const ps=points.map(projection);
      if(ps.every(p=>p[2]>.04)) faces.push([ps.reduce((a,p)=>a+p[2],0)/ps.length,ps,color,edge]);
    }
    function flush(){
      faces.sort((a,b)=>b[0]-a[0]);
      for(const [,ps,c,edge] of faces) path(ps,c,edge,.65);
      faces.length=0;
    }
    // Homogeneous scene primitives. Independent end caps and axles keep the tire spin visible.
    function solid(A,B,light,dark,edges){
      face(A,dark,edges);face(B,light,edges);
      for(let i=0;i<A.length;i++){
        const j=(i+1)%A.length;
        face([A[i],A[j],B[j],B[i]], i<A.length/2?dark:light,edges);
      }
    }
    function box(at,x,y,z,a,light,dark){
      const [cx,cy,cz]=at;
      const side=t=>[[-x,-y],[x,-y],[x,y],[-x,y]].map(([u,v])=>turn([u/2,v/2,cz+t*z/2],[cx,cy,a]));
      solid(side(-1),side(1),light,dark,"#09162380");
    }
    function tube(a,b,r,light,dark,n=10,spin=0){
      const k=unit(a,b);
      const i=unit([0,0,0],cross(k,Math.abs(k[2])>.95?[0,1,0]:[0,0,1])),j=cross(k,i);
      const rim=(o,radius)=>ring(n,t=>add(o,add(axis(i,radius*Math.cos(t+spin)),axis(j,radius*Math.sin(t+spin)))));
      const A=rim(a,r),B=rim(b,r);
      if(spin===null){solid(A,B,light,dark);return;}
      for(let u=0;u<n;u++){
        const v=(u+1)%n;
        face([A[u],A[v],B[v],B[u]],u===0||u===n/2?light:dark,"#00000035");
        for(const [o,R] of [[a,A],[b,B]]) face([o,R[u],R[v]],u===0?light:"#253541");
      }
    }
    const pipe=(a,b,r,color,shade)=>tube(a,b,r,color,shade,10,null);
    const {width:fw,height:fh,timber,zones}=model.field;
    const pos=(x,y,z=0)=>turn([x,y,z],body);
    const bg=ctx.createLinearGradient(0,0,0,h);
    bg.addColorStop(0,"#09131f");bg.addColorStop(1,"#152632");ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);
    const footprint=([x,y,X,Y],c)=>path([[x,y,0],[X,y,0],[X,Y,0],[x,Y,0]].map(projection),c,null);
    footprint([0,0,fw,fh],"#142735");
    for(const [key,extent] of Object.entries(zones)) footprint(extent,key.startsWith("Red")?"#7b364c":"#22578d");
    for(let x=0;x<=fw;x+=.25) line([x,0,0],[x,fh,0],x%1?"#1c3546":"#315267");
    for(let y=0;y<=fh;y+=.25) line([0,y,0],[fw,y,0],y%1?"#1c3546":"#315267");
    for(const [x,y,X,Y] of timber){
      // Split long beams to avoid hiding the robot when the near end is behind the camera.
      const n=Math.ceil(Math.max(X-x,Y-y)/.3);
      const dx=(X-x)/(X-x>Y-y?n:1), dy=(Y-y)/(Y-y>X-x?n:1);
      for(let i=0;i<n;i++){
        const at=[x+dx*(.5+(dx>dy?i:0)),y+dy*(.5+(dy>dx?i:0)),.045];
        box(at,dx,dy,.09,0,"#d7b882","#93724f");
      }
    }
    flush();
    const trajectory=field?.trajectory||f.trail;
    if (localized && trajectory?.length) {
      const trail=trajectory.map(([x,y])=>projection([x,y,.005])).filter(pt=>pt[2]>.03);
      path(trail,null,"#54e7d586",2);
    }
    if(f.scan.fresh && $("cloud").checked){
      ctx.fillStyle="#85caff";
      for(const [x,y] of f.scan.points||[]) {
        const [u,v,d]=projection(pos(x,y,model.base_z+model.lidar[2]));
        if(d>.03)ctx.fillRect(u-1,v-1,2.5,2.5);
      }
    }
    const mods=model.modules;
    function ghost(pose,color) {
      const g=(x,y,z)=>turn([x,y,z],pose);
      const tri=mods.map(m=>g(m.x,m.y,.065));
      ctx.setLineDash([5,3]);
      for(let i=0;i<3;i++){
        line(tri[i],tri[(i+1)%3],color,2);
        line(tri[i],g(0,0,.18),color,1);
      }
      line(g(0,0,.12),g(.32,0,.12),color,2);
      ctx.setLineDash([]);
    }
    if(odom && $("ghost").checked) {
      for(const [v,color] of [[p.wheel_pose,amber],[p.raw_pose,purple]]) {
        if(v.fresh&&v.pose)ghost(relative(v.pose,odom,body),color);
      }
    }
    const status=data.central;
    const accent=local||localized?teal:gray;
    const vertices=mods.map(m=>pos(m.x,m.y,.083));
    const shadow=ring(36,t=>projection(pos(.29*Math.cos(t),.29*Math.sin(t),.001)));
    path(shadow,"#04121d80",null);
    for(let i=0;i<3;i++){
      const m=mods[i],u=data.units[i],st=u.state;
      const valid=u.state_fresh&&Number.isFinite(st?.steer_deg);
      const a=m.azimuth+(valid?st.steer_deg*pi/180:0);
      const radius=model.radius, color=!valid?gray:u.level==="fault"?red:teal;
      const wheel=(x,y,z)=>turn(turn([x,y,z],[m.x,m.y,a]),body);
      const sign=status.polarity_mask&(1<<i)?-1:1;
      const rate=valid&&Number.isFinite(st.wheel_rpm)?st.wheel_rpm*pi/30:0;
      const dt=timeline?(timeline.playing?timeline.speed:0):1;
      const spin=sign*((f.spin[i]||0)+rate*(frozen?0:Math.min(.2,(now-seen)/1000)*dt));
      tube(wheel(0,-.021,radius),wheel(0,.021,radius),radius,color,"#0b1117",16,spin);
      pipe(wheel(0,0,.063),wheel(0,0,.093),.046,color,"#314963");
      for(const side of [-1,1]) pipe(wheel(0,side*.025,radius),wheel(0,side*.025,.07),.006,"#b8ccdd","#5d7488");
      pipe(wheel(0,0,.1),wheel(.079,0,.1),.006,color,"#1d746f");
      pipe(vertices[i],vertices[(i+1)%3],.014,"#89b1c7","#466579");
      pipe(vertices[i],pos(0,0,.07),.013,"#9db8cc","#334e64");
      const mid=[m.x*.72,m.y*.72];
      for(const n of [-1,1]){
        const x=mid[0]+n*.03*Math.sin(m.azimuth),y=mid[1]-n*.03*Math.cos(m.azimuth);
        pipe(pos(x,y,.074),pos(x,y,.14),.021,"#93a8bf","#4e6479");
      }
    }
    pipe(pos(0,0,.065),pos(0,0,.11),.116,"#365471","#253444");
    pipe(pos(0,0,.11),pos(0,0,.118),.074,accent,"#266264");
    const [lx,ly,lz]=model.lidar;
    box(pos(lx,ly,model.base_z+lz),.054,.064,.055,body[2],"#6586aa","#17477a");
    for(const dy of [-.025,.025]) pipe(pos(.26,0,.092),pos(.208,dy,.092),.006,accent,accent);
    // Twin battery packs and the upper support are schematic. Coordinates of
    // the moving endpoints come from the URDF chain, including the jaw slide.
    for (const side of [-1,1]) {
      box(pos(-.065,side*.072,.113),.119,.055,.044,body[2],"#537088","#2f465e");
      for (const dx of [-.094,-.032])box(pos(dx,side*.072,.136),.011,.056,.003,body[2],"#9eb2c6","#546a7c");
    }
    if (f.arm) {
      const measured=f.arm.theta_measured;
      const armPipe=(a,b,r,color,shade)=>pipe(a,b,r,measured?color:gray,measured?shade:"#46515d");
      const local=k=>turn(f.arm[k],body);
      const pivot=local("pivot"),car=local("carriage"),slide=local("slider"),cup=local("cup"),jaw=local("jaw");
      const top=add(pivot,[0,0,.505]);
      const rail=unit(slide,jaw);
      for(const d of [-.024,.024])armPipe(add(pivot,axis(rail,d)),add(top,axis(rail,d)),.011,"#b4cadc","#4f6c84");
      armPipe(car,slide,.016,"#8bb1ca","#394d65");
      armPipe(slide,add(jaw,[0,0,.017]),.014,"#c3d7e2","#496379");
      armPipe(slide,cup,.01,"#e8a84c","#865c35");
      armPipe(cup,add(cup,[0,0,.034]),.043,"#ffbd58","#b57029");
      if([1,2].includes(status.upper?.gripper_state))
        armPipe(jaw,add(jaw,[0,0,-.085]),.014,"#cc9df6","#7548a4");
      const fixed=add(slide,axis(rail,.595));
      armPipe(fixed,add(fixed,[0,0,-.1]),.012,"#cc9df6","#7548a4");
      if(!wide){
        flush();
        if (measured) {
          label(add(cup,[0,0,.08]),"VC",amber);
          label(add(jaw,[0,0,.055]),"GRIP",purple);
        } else label(top,"θ 未計測",gray);
      }
    }
    flush();
    if (!wide) mods.forEach((m,i)=>{
      const u=data.units[i];
      const value=u.diag_fresh?(u.total_current_a??u.diag?.total_current_a):null;
      label(pos(1.56*m.x,1.56*m.y,.072),"U"+(i+1)+" "+fmt(value)+"A"+(u.level==="fault"?" !":""),
        u.level==="fault"?red:u.state_fresh?teal:gray);
    });
    else label(pos(0,0,.42),localized?"MAP":odom?"ODOM":"未測位",accent);
    text("cameraNote",(localized?"map · FULL":local?"地図未整合 · 中央を仮原点":"姿勢未受信 · 参考配置")+
      "　ドラッグで回転 / ＋− で拡縮");
  }

  let previousFrame=0;
  function animate(t) {
    if (model && data && (dirty || (t-previousFrame>=30 && !frozen && t-seen<220 && (!timeline||timeline.playing)))) {
      draw(t);dirty=false;previousFrame=t;
    }
    requestAnimationFrame(animate);
  }
  requestAnimationFrame(animate);
  async function control(action,extra={}) {
    const r=await post("/api/replay",{action,...extra});
    if (r) timeline=r;
  }
  const toggle=()=>control(timeline?.playing?"pause":"play");
  $("play").onclick=toggle;
  $("speed").onchange=e=>control("speed",{speed:+e.target.value});
  $("autoPause").onchange=e=>control("pause_on_anomaly",{enabled:e.target.checked});
  $("prevIncident").onclick=()=>control("jump",{kind:"anomaly",previous:true});
  $("nextIncident").onclick=()=>control("jump",{kind:"anomaly"});
  $("nextState").onclick=()=>control("jump",{kind:"state"});
  $("markerList").onchange=e=>{if(e.target.value!=="")control("seek",{time_s:+e.target.value});};
  $("seek").oninput=async e=>{
    nextSeek=+e.target.value;
    if(seekBusy)return;
    seekBusy=true;
    try {
      while(nextSeek!=null){
        const time_s=nextSeek;nextSeek=null;
        await control("seek",{time_s});
      }
    } finally {seekBusy=false;}
  };
  async function scrub(r) {
    $("scrub").hidden=!r;
    if(!r){loadedId=null;return;}
    $("play").textContent=r.playing?"一時停止":"再生";
    $("btnPause").textContent=r.playing?"一時停止":"再開";
    text("timeText",fmt(r.time_s,3)+" / "+fmt(r.duration_s,2)+" s"+(r.estimated?"（時刻補完あり）":"")+
      (r.truncated?"（末尾欠損・一部再生）":""));
    $("seek").max=r.duration_s||1;
    if(!seekBusy)$("seek").value=r.time_s;
    $("speed").value=String(r.speed);
    $("autoPause").checked=r.pause_on_anomaly;
    if(loadedId===r.id)return;
    loadedId=r.id;
    const meta=await (await fetch("/api/replay")).json();
    if(!meta || meta.id!==loadedId)return;
    $("markerList").replaceChildren(new Option("遷移・異常 "+meta.markers.length+" 件",""));
    $("ticks").replaceChildren();
    for(const m of meta.markers){
      const a=m.kind==="anomaly"?"異常":"遷移";
      const caption=fmt(m.time_s,3)+" s　"+a+"　"+m.label;
      $("markerList").add(new Option(caption,String(m.time_s)));
      const tick=document.createElement("i");
      tick.title=caption;tick.className=m.kind;
      tick.style.left=100*m.time_s/(r.duration_s||1)+"%";
      tick.onclick=()=>control("seek",{time_s:m.time_s});
      $("ticks").append(tick);
    }
  }

  function render(s,live) {
    document.body.classList.remove("sourceLost");
    data=s;field=live;seen=performance.now();dirty=true;
    if(timeline && !s.replay)text("btnPause","一時停止");
    timeline=s.replay;
    scrub(timeline).catch(()=>{loadedId=null;});
    const d=s.diagnosis,f=s.flight,pad=d.input;
    for(const k of ["Request","Stage","Reason","Resume"])text("why"+k,d[k.toLowerCase()]);
    $("whyLine").className=d.blockers.length?(d.blockers[0].priority<=20?"alarm":"wait"):"";
    text("blockCount",d.blockers.length+" 件");
    const list=$("blockers"),offset=list.scrollTop;
    list.replaceChildren();
    for(const b of d.blockers){
      const item=document.createElement("li"),sub=document.createElement("small");
      item.textContent=b.reason;
      sub.textContent=b.source+" · "+b.code+(b.evidence!=null?" ("+b.evidence+")":"")+"　"+b.resume;
      item.append(sub);list.append(item);
    }
    list.scrollTop=offset;
    text("inspectionNotes",d.notes.join(" ／ "));
    text("padText",(d.multi?"自動往復　物理R1不要・Options単独\n":"")+
      (pad.observed?"標本 "+age(pad.age_ms)+"　中立 "+flag(pad.neutral)+"　Options "+flag(pad.options)+
        "\n物理R1 "+flag(pad.pad_r1)+"　許可R1 "+flag(pad.r1)+"　他 "+flag(pad.extra)+"　○ "+flag(pad.circle):
        "入力標本なし"));
    text("lastEdge",pad.event+" · "+pad.edges+" 回"+(pad.duration_ms!=null?" / "+pad.duration_ms+" ms":"")+
      "\nARM要求 "+age(pad.arm_age_ms)+"　中立解放 "+(pad.observed?flag(pad.released):"—")+
      (pad.command_age_ms==null?"":"\nROS標本 "+age(pad.command_age_ms)+"　Options "+flag(pad.sampled_options)));
    $("badges").replaceChildren();
    for(const [key,name,color] of [["odom","中央融合",teal],["wheel_pose","測定輪",amber],["raw_pose","F405生",purple]]){
      const v=f.poses[key];
      pill(name+(v.derived?"積分":"")+" "+(v.fresh?"有効 ":v.age_ms==null?"":"失効 ")+age(v.age_ms),v.fresh?color:gray);
    }
    pill("地図 "+(["ODOM","PARTIAL","FULL","LOST"][f.localization.mode]||"—")+" "+age(f.localization.age_ms),
      f.localization.full?teal:gray);
    pill("LiDAR "+(f.scan.fresh?(f.scan.points?.length||0)+"点 ":"")+age(f.scan.age_ms),f.scan.fresh?"#8dcaff":gray);
    $("moduleReadings").replaceChildren();
    for(const u of s.units){
      const row=document.createElement("div"),st=u.state;
      row.style.color=u.level==="fault"?red:u.state_fresh?teal:gray;
      row.textContent="U"+u.unit_id+"　"+(u.state_fresh?fmt(st.steer_deg)+"°　"+fmt(st.wheel_rpm,0)+" rpm　"+
        fmt(u.diag_fresh?u.total_current_a:null)+" A　"+(u.fault_history?"履歴 ":"")+(u.fault_name||""):"未受信／失効");
      $("moduleReadings").append(row);
    }
    const a=s.central.upper;
    const theta=f.arm?.theta_measured?fmt(a.theta_rad*180/pi)+"°":"未計測";
    $("armText").style.color=f.arm?.theta_measured?"":gray;
    text("armText",f.arm?"θ "+theta+"　Z "+fmt(a.z_m*1000)+" / R "+fmt(a.r_m*1000)+" mm　グリッパー "+
      (["不明","閉","開"][a.gripper_state]||"不明"):"上半身の姿勢未取得");
  }
  function disconnect() {
    data=field=timeline=loadedId=nextSeek=null;
    ctx.clearRect(0,0,canvas.width,canvas.height);
    document.body.classList.add("sourceLost");
    $("scrub").hidden=true;
    $("whyLine").className="alarm";
    $("overallBadge").className="overall-badge overall-IDLE";
    text("overallBadge","通信途絶");
    text("btnPause","一時停止");
    text("whyRequest","—");
    text("whyStage","状態不明");
    text("whyReason","監視通信が途絶");
    text("whyResume","最新データを確認");
    for(const id of ["blockCount","blockers","inspectionNotes","badges","padText","lastEdge","armText",
      "moduleReadings","cameraNote","op","reason","enable","peers","control","alertStrip","markerList","ticks"])
      $(id).replaceChildren();
  }
  return {render,interval:()=>timeline?80:200,freeze:v=>{frozen=v;},replaying:()=>!!timeline,toggle,disconnect};
}
