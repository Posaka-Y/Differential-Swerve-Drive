/* Offline recorder, common camera and 2D perspective fallback. Metres, REP-103, Z up. */
"use strict";
const FlightMath = (() => {
  const turn = ([x,y,z=0], [a,b,yaw]) =>
    [a+x*Math.cos(yaw)-y*Math.sin(yaw), b+x*Math.sin(yaw)+y*Math.cos(yaw), z];
  function relative(pose,odom,world) {
    const [x,y] = turn([pose[0]-odom[0],pose[1]-odom[1]],[0,0,-odom[2]]);
    return [...turn([x,y],world).slice(0,2),world[2]+pose[2]-odom[2]];
  }
  function project(target,az,el,d,w,h,focal) {
    const ca=Math.cos(az), sa=Math.sin(az), ce=Math.cos(el), se=Math.sin(el);
    return ([x,y,z])=>{
      x-=target[0]; y-=target[1]; z-=target[2];
      const along=ca*x+sa*y, depth=d+ce*along-se*z, f=(focal??Math.min(h*1.15,w*.92))/Math.max(.03,depth);
      return [w/2+(sa*x-ca*y)*f,h*(focal ? .5 : .54)-(se*along+ce*z)*f,depth];
    };
  }
  // Interpolate across the angle wrap nearest the expected displacement. A
  // rolling tire may complete several turns between two browser snapshots.
  function angleBetween(from,to,t,expected=0) {
    const tau=2*Math.PI;
    const turns=Math.round((expected-(to-from))/tau);
    return from+t*(to-from+turns*tau);
  }
  return {turn,relative,project,angleBetween};
})();
if (typeof module!=="undefined") module.exports=FlightMath;

function mountRecorder($,post) {
  const {turn,relative,project}=FlightMath, pi=Math.PI;
  const canvas=$("perspective"), ctx=canvas.getContext("2d");
  const teal="#56e1cf", amber="#ffc269", purple="#d5a1ff", gray="#92a7bc", red="#ff847d";
  let model, data, field, frozen=false, wide=false, dirty=true, seen=0;
  let view="follow", az, el, dist, loadedId=null, seekBusy=false, nextSeek=null;
  let inFlightSeek=null;
  let timeline, cad, loading=false, wantCad=true, lost=false, transition;
  let pinnedUnit=null, hoveredUnit=null;
  const surface=$("viewport"), gpu=$("cadView");
  const fmt=(x,n=1)=>Number.isFinite(x)?(Math.abs(x)<.5*10**-n?0:x).toFixed(n):"—";
  const flag=x=>x==null?"?":x?"ON":"OFF";
  const age=x=>x==null?"未観測":x+" ms";
  const clamp=(x,l,h)=>Math.min(h,Math.max(l,x));
  const text=(id,v)=>{if($(id).textContent!==v)$(id).textContent=v;};
  const dot=(name,level)=>{$(name).className="dot "+level;};
  const add=(a,b)=>a.map((x,i)=>x+b[i]);
  const axis=(a,b)=>a.map((x,i)=>x*b);
  const unit=(a,b)=>{const d=b.map((x,i)=>x-a[i]);return axis(d,1/(Math.hypot(...d)||1));};
  const cross=([a,b,c],[x,y,z])=>[b*z-c*y,c*x-a*z,a*y-b*x];
  const ring=(n,fn)=>Array.from({length:n},(_,i)=>fn(2*pi*i/n,i));
  const pill=(label,color)=>{
    const row=document.createElement("span");
    row.style.color=color; row.textContent=label; $("badges").append(row);
  };
  const pressed=(id,yes)=>$(id).setAttribute("aria-pressed",String(yes));
  function displayModel() {
    const active=!!(cad && wantCad && !lost && data);
    gpu.hidden=!active;
    canvas.hidden=active;
    pressed("cad",active);
    pressed("simple",!active);
    $("referenceOption").hidden=!(active && timeline?.has_upper===false);
    dirty=true;
  }
  function unavailable() {
    wantCad=false;
    displayModel();
    text("cadStatus","CAD 読込不可 · 簡易表示");
  }
  async function loadCad() {
    if(!model || loading || cad || !wantCad)return;
    loading=true;
    text("cadStatus","CAD 読込中…");
    try {
      const {createCad}=await import("/cad.mjs");
      cad=await createCad(gpu,model);
      text("cadStatus","");
      displayModel();
    } catch {
      if(wantCad)unavailable();
    } finally {loading=false;}
  }
  $("cad").onclick=()=>{
    wantCad=true;
    text("cadStatus",lost?"WebGL の復旧待ち":"");
    displayModel();
    loadCad();
  };
  $("simple").onclick=()=>{wantCad=false;text("cadStatus","");displayModel();};
  gpu.addEventListener("webglcontextlost",e=>{
    e.preventDefault();lost=true;displayModel();
    if(wantCad)text("cadStatus","WebGL の復旧待ち · 簡易表示中");
  });
  gpu.addEventListener("webglcontextrestored",()=>{
    lost=false;displayModel();text("cadStatus","");
  });
  fetch("/api/model").then(r=>{if(!r.ok)throw Error("model");return r.json();}).then(m=>{
    model=m;
    text("fieldSize",m.field.width.toFixed(3)+" × "+m.field.height.toFixed(3)+" m");
    dirty=true;
    loadCad();
  }).catch(()=>text("recError","機体定数を取得できません"));
  new ResizeObserver(()=>{dirty=true;}).observe(surface);
  const zoom=k=>{dist=clamp(dist*k,.66,45);dirty=true;};
  $("closer").onclick=()=>zoom(.8);
  $("farther").onclick=()=>zoom(1.25);
  const views=["follow","above","wide"];
  function setView(id) {
    view=id;wide=id==="wide";
    az=id==="follow" ? .24 : pi/2;
    el=id==="follow" ? .305 : pi/2-.001;
    dist=wide?19:id==="above"?2.55:2.10;
    views.forEach(v=>pressed(v,v===id));
    $("bearings").hidden=!wide;
    $("miniMap").hidden=wide;
    text("locationTitle",wide?"舵角":"位置");
    const label=wide?"機体追従に戻る":"全景";
    $("miniWide").title=label;
    $("miniWide").setAttribute("aria-label",label);
    dirty=true;
  }
  setView("follow");
  for (const id of views) $(id).onclick=()=>setView(id);
  $("resetView").onclick=()=>setView(view);
  $("miniWide").onclick=()=>{setView(wide?"follow":"wide");surface.scrollIntoView({block:"nearest"});};
  new ResizeObserver(()=>{dirty=true;}).observe($("miniWide"));
  for (const id of ["ghost","cloud","trail","showReference"]) $(id).onchange=()=>{dirty=true;};
  const orbit=(x,y)=>{az+=x;el=clamp(el+y,.10,pi/2-.001);dirty=true;};
  const fingers=new Map();
  const gap=([a,b])=>Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
  surface.onwheel=e=>{e.preventDefault();zoom(Math.exp(.001*e.deltaY));};
  surface.ondblclick=()=>setView(view);
  surface.onpointerdown=e=>{
    if(e.button!==0)return;
    fingers.set(e.pointerId,e);
    surface.setPointerCapture(e.pointerId);
  };
  surface.onlostpointercapture=surface.onpointercancel=surface.onpointerup=e=>fingers.delete(e.pointerId);
  surface.onpointermove=e=>{
    const prev=fingers.get(e.pointerId);
    if(!prev)return;
    const before=[...fingers.values()];
    fingers.set(e.pointerId,e);
    if(fingers.size===1)orbit((prev.clientX-e.clientX)*.009,(e.clientY-prev.clientY)*.009);
    if(fingers.size===2)zoom(Math.max(1,gap(before))/Math.max(1,gap([...fingers.values()])));
  };
  surface.onkeydown=e=>{
    const d={ArrowLeft:[-.1,0],ArrowRight:[.1,0],ArrowDown:[0,-.1],ArrowUp:[0,.1]}[e.key];
    if (d) {e.preventDefault();orbit(...d);}
    if(["+","=","-"].includes(e.key)) {e.preventDefault();zoom(e.key==="-"?1.25:.8);}
  };

  // Resolve all frames once, including the exact same polarity and freshness
  // for the GLB, comparison overlays, fallback and instrument panel.
  function observations() {
    const f=data.flight, p=f.poses;
    const odom=p.odom.fresh?p.odom.pose:null;
    const live=field?.localization_pose;
    const map=f.map_display?p.map_pose.pose:live && f.localization.full?[live.x,live.y,live.yaw_deg*pi/180]:null;
    const localized=!!map, partial=f.map_display==="partial";
    const home=[model.field.width/2,model.field.height/2,0];
    const local=odom||(p.raw_pose.fresh?p.raw_pose.pose:null);
    const pose=localized?map:local?[home[0]+local[0],home[1]+local[1],local[2]]:home;
    const trail=localized && $("trail").checked ? field?.trajectory||f.trail : [];
    const partialTrail=new Set(field?.trajectory?[]:f.partial_trail);
    const scan=f.scan.fresh && $("cloud").checked ? f.scan.points||[] : [];
    const ghosts=[p.wheel_pose,p.raw_pose].map(v=>
      odom && $("ghost").checked && v.fresh && v.pose ? relative(v.pose,odom,pose) : null);
    return {odom,home,local,pose,localized,partial,trail,partialTrail,scan,ghosts};
  }
  function draw(now) {
    const w=surface.clientWidth,h=surface.clientHeight;
    if(!w || !h)return;
    const state=observations(),{localized,local,pose,home}=state;
    const scale=Math.min(2,window.devicePixelRatio||1,Math.sqrt(2200000/(w*h)));
    const f=data.flight, upper=f.arm?data.central.upper:null;
    const reference=!gpu.hidden && timeline?.has_upper===false && $("showReference").checked;
    const tall=!!upper || reference;
    const focal=Math.min(h*2.28,w*1.95);
    const fit = Math.max(model.field.width/Math.max(w-76,1),model.field.height/Math.max(h-124,1));
    const distance=wide ? dist/19*focal*fit : dist;
    const elapsed=frozen||timeline?0:clamp((now-seen)/1000,0,.15);
    const wheels=model.modules.map((m,i)=>{
      const u=data.units[i], s=u.state;
      const valid=!!u.state_fresh && Number.isFinite(s?.steer_deg);
      const angle=m.azimuth+(valid?s.steer_deg*pi/180:0);
      const sign=data.central.polarity_mask&(1<<i)?-1:1;
      const rate=valid && Number.isFinite(s?.wheel_rpm)?s.wheel_rpm*pi/30:0;
      const spin=valid?sign*((f.spin[i]||0)+rate*elapsed):0;
      return {angle,spin,valid};
    });
    const frame={...state,w,h,scale,focal,az,el,dist:distance,wide,wheels,upper,reference,rollerSpin:f.roller_spin};
    if(transition) {
      const t=clamp((now-seen)/transition.duration,0,1);
      if(t<1)interpolate(frame,t);
      else transition=null;
    }
    frame.target=wide?home:[frame.pose[0],frame.pose[1],view==="above" ? 0 : tall ? .27 : .073];
    if(!gpu.hidden && cad) {
      try {cad.draw(frame);}
      catch {unavailable();}
    }
    if(gpu.hidden)drawSimple(frame);
    drawGizmo(frame);
    if(wide)drawSteering(frame);
    else drawMap(frame);
    const notes=[];
    if(!localized)notes.push(local?"地図未整合 · 仮原点":"姿勢未受信 · 参考配置");
    if(state.partial) {
      const axes=["x","y","yaw"].filter(k=>f.localization["constrained_"+k]===false);
      notes.push("部分測位"+(axes.length?" · "+axes.join("/").toUpperCase()+" 未拘束":""));
    }
    if(upper?.theta_rad===0)notes.push("θ 未計測");
    const missing=wheels.flatMap((wheel,i)=>wheel.valid?[]:["U"+(i+1)]);
    if(missing.length)notes.push(missing.join("/")+" 舵角未取得 · 灰色は参考向き");
    text("cameraNote",notes.join(" ／ "));
    $("cameraNote").classList.toggle("partial",state.partial);
    text("poseFrame",state.partial?"部分測位":localized?"全方向測位":local?state.odom?"ODOM":"F405":"未測位");
    $("poseFrame").title=notes.join(" ／ ");
    $("poseFrame").className=state.partial?"partial":localized?"full":"";
    text("scanInfo","LiDAR　"+(!$("cloud").checked?"非表示":f.scan.fresh?state.scan.length+" 点":f.scan.age_ms==null?"未受信":"失効"));
    text("armLabel",upper?(upper.theta_rad===0?"θ 未計測":"上半身の計測値"):
      reference?"上半身は参考姿勢":timeline?.has_upper===false?"上半身は非表示":"上半身未取得");
    dot("poseDot",state.partial?"warn":localized?"ok":local?"warn":"");
    const displayed=localized?pose:local;
    text("posX",fmt(displayed?.[0],3));text("posY",fmt(displayed?.[1],3));
    text("degrees",displayed?fmt(displayed[2]*180/pi,1):"—");
    text("poseReport",displayed?
      "X "+fmt(displayed[0],3)+" m　Y "+fmt(displayed[1],3)+" m　Yaw "+fmt(displayed[2],3)+" rad":"未測位");
  }

  function interpolate(frame,t) {
    const prev=transition.data, old=prev.flight;
    const a=transition.pose, b=frame.pose;
    const between=FlightMath.angleBetween;
    frame.pose=[a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1]),between(a[2],b[2],t)];
    frame.ghosts=frame.ghosts.map(g=>g?relative(g,b,frame.pose):null);
    frame.wheels.forEach((w,i)=>{
      const unit=prev.units[i], last=unit.state;
      if(!w.valid || !unit.state_fresh || !Number.isFinite(last?.steer_deg))return;
      w.angle=between(model.modules[i].azimuth+last.steer_deg*pi/180,w.angle,t);
      const sign=prev.central.polarity_mask&(1<<i)?-1:1;
      const expected=sign*(last.wheel_rpm||0)*pi/30*transition.dt;
      w.spin=between(sign*(old.spin[i]||0),w.spin,t,expected);
    });
    if(frame.upper && old.arm && old.arm.theta_measured && data.flight.arm.theta_measured) {
      frame.upper={...frame.upper};
      for(const key of ["theta_rad","z_m","r_m"]) {
        const from=prev.central.upper[key];
        frame.upper[key]=from+t*(frame.upper[key]-from);
      }
    }
  }

  // Only interpolate consecutive playback samples. A pause, seek, source
  // change, boot change or loss of map registration snaps to the exact data.
  function playbackTransition(s,now) {
    const a=data?.replay, b=s.replay;
    if(!model || !a?.playing || !b?.playing || a.id!==b.id ||
        data.central.boot_id!==s.central.boot_id || data.central.polarity_mask!==s.central.polarity_mask ||
        !data.flight.map_display || !s.flight.map_display)return null;
    const dt=b.time_s-a.time_s;
    const pose=data.flight.poses.map_pose.pose, to=s.flight.poses.map_pose.pose;
    if(dt<=0 || dt>.25 || Math.hypot(to[0]-pose[0],to[1]-pose[1])>.5)return null;
    return {data,pose,dt,duration:clamp(now-seen,16,100)};
  }

  function drawSimple(frame) {
    const {w,h,scale,target,dist,pose:body,localized,local,odom,trail,scan,ghosts,wheels}=frame;
    const f=data.flight;
    if(canvas.width!==Math.round(w*scale)||canvas.height!==Math.round(h*scale)) {
      canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
    }
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,w,h);
    const projection=project(target,az,el,dist,w,h,frame.focal);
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
    for(let i=1;i<trail.length;i++) {
      const partial=frame.partialTrail.has(i)||frame.partialTrail.has(i-1);
      line([...trail[i-1],.005],[...trail[i],.005],partial?amber:teal,2);
    }
    if(scan.length){
      ctx.fillStyle="#85caff";
      for(const [x,y] of scan) {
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
    ghosts.forEach((g,i)=>{if(g)ghost(g,i?purple:amber);});
    const status=data.central;
    const accent=local||localized?teal:gray;
    const vertices=mods.map(m=>pos(m.x,m.y,.083));
    const shadow=ring(36,t=>projection(pos(.29*Math.cos(t),.29*Math.sin(t),.001)));
    path(shadow,"#04121d80",null);
    for(let i=0;i<3;i++){
      const m=mods[i],u=data.units[i],{valid,angle:a,spin}=wheels[i];
      const radius=model.radius, color=!valid?gray:u.level==="fault"?red:teal;
      const wheel=(x,y,z)=>turn(turn([x,y,z],[m.x,m.y,a]),body);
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
      const value=DriveTrace.current(u);
      label(pos(1.56*m.x,1.56*m.y,.072),"U"+(i+1)+" "+fmt(value)+"A"+(u.level==="fault"?" !":""),
        u.level==="fault"?red:u.state_fresh?teal:gray);
    });
    else label(pos(0,0,.42),frame.partial?"PARTIAL":localized?"MAP":odom?"ODOM":"未測位",frame.partial?amber:accent);
  }

  // Same map yaw and steer angles as the CAD, including any display interpolation.
  // The white bar is an axis. It doesn't claim a travel direction from wheel RPM.
  function drawSteering({pose,wheels,scale}) {
    const cv=$("bearings"), mini=$("miniWide");
    const n=Math.min(mini.clientWidth,mini.clientHeight);
    if(!n)return;
    const size=Math.round(n*scale);
    if(cv.width!==size || cv.height!==size)cv.width=cv.height=size;
    const c=cv.getContext("2d");
    c.setTransform(scale,0,0,scale,size/2,size/2);
    c.clearRect(-n/2,-n/2,n,n);
    const pivots=model.modules.map(m=>{
      const a=pose[2]+m.azimuth;
      return [Math.cos(a)*n*.234,-Math.sin(a)*n*.234];
    });
    c.lineWidth=Math.max(1,n*.005);c.strokeStyle="#596166";c.beginPath();
    for(const [x,y] of pivots)c.lineTo(x,y);
    c.closePath();c.stroke();
    c.save();c.rotate(-pose[2]);
    c.fillStyle=teal;c.beginPath();c.moveTo(.071*n,0);c.lineTo(-.04*n,-.044*n);
    c.lineTo(-.02*n,0);c.lineTo(-.04*n,.044*n);c.closePath();c.fill();c.restore();
    c.font="500 "+clamp(n*.093,8.5,14)+"px monospace";
    c.textAlign="center";c.textBaseline="middle";
    pivots.forEach(([x,y],i)=>{
      const valid=wheels[i].valid, active=(hoveredUnit??pinnedUnit)===i;
      const ink=!valid?gray:data.units[i].level==="fault"?red:active?teal:"#e2e7e8";
      c.fillStyle=ink;c.fillText("U"+(i+1),x*1.72,y*1.72);
      c.save();c.translate(x,y);
      c.beginPath();c.arc(0,0,n*.096,0,pi*2);c.fillStyle="#202527";c.fill();
      c.strokeStyle=active?ink:"#657077";c.stroke();
      if(valid){
        c.rotate(-pose[2]-wheels[i].angle);
        c.lineCap="round";c.lineWidth=n*.051;c.strokeStyle=ink;
        c.beginPath();c.moveTo(-n*.059,0);c.lineTo(n*.059,0);c.stroke();
      } else {c.fillStyle=gray;c.fillText("?",0,0);}
      c.restore();
    });
  }

  function drawMap({pose,localized,trail,scale,partial,partialTrail}) {
    const cv=$("miniMap");
    const size=Math.round(cv.clientWidth*scale);
    if(!size)return;
    const {width,height,timber,zones}=model.field;
    const unit=size/width;
    if(cv.width!==size) {cv.width=size;cv.height=Math.round(height*unit);}
    const c=cv.getContext("2d");
    c.setTransform(unit,0,0,-unit,0,cv.height);
    c.clearRect(0,0,width,height);
    c.fillStyle="#a0afbc";
    for(const [x,y,r,t] of timber)c.fillRect(x,y,Math.max(1.25*scale/unit,r-x),Math.max(1.25*scale/unit,t-y));
    for(const [key,[x,y,r,t]] of Object.entries(zones)){
      c.fillStyle=key.startsWith("Red")?"#e06066":"#588ced";
      c.fillRect(x,y,r-x,t-y);
    }
    if(!localized)return;
    c.lineWidth=1.6*scale/unit;
    c.lineCap="round";
    for(let i=1;i<trail.length;i++){
      c.strokeStyle=partialTrail.has(i)||partialTrail.has(i-1)?amber:teal;
      c.beginPath();
      c.moveTo(...trail[i-1]);c.lineTo(...trail[i]);c.stroke();
    }
    c.translate(pose[0],pose[1]);
    c.rotate(pose[2]);
    c.beginPath();
    c.moveTo(.48,0);
    c.lineTo(-.32,.32);
    c.lineTo(-.16,0);
    c.lineTo(-.32,-.32);
    c.closePath();
    c.fillStyle=partial?amber:teal;
    c.strokeStyle="#0b161d";
    c.lineWidth=1.3*scale/unit;
    c.stroke();c.fill();
  }

  function drawGizmo({w,h,scale,focal,dist,target,pose,localized,partial}) {
    const cv=$("gizmo"),c=cv.getContext("2d");
    if(cv.width!==Math.round(w*scale)||cv.height!==Math.round(h*scale)){
      cv.width=Math.round(w*scale);cv.height=Math.round(h*scale);
    }
    c.setTransform(scale,0,0,scale,0,0);
    c.clearRect(0,0,w,h);
    const len=w<540?24:33;
    const x=2*len,y=h-(w<540?80:96);
    const sin=Math.sin(az),cos=Math.cos(az),up=Math.sin(el);
    c.font="600 12px sans-serif";
    c.lineWidth=2.3;
    c.textAlign="center";c.textBaseline="middle";
    for(const [label,color,dx,dy] of [["X",red,sin,-up*cos],["Y","#89dc88",-cos,-up*sin],["Z","#62aeff",0,-Math.cos(el)]]){
      if(Math.hypot(dx,dy)<.20)continue;
      c.save();
      c.translate(x,y);
      c.rotate(Math.atan2(dy,dx));
      const r=len*Math.hypot(dx,dy);
      c.strokeStyle=c.fillStyle=color;
      c.beginPath();c.moveTo(0,0);c.lineTo(r,0);c.stroke();
      c.beginPath();c.moveTo(r+5,0);c.lineTo(r-2,-3);c.lineTo(r-2,3);c.fill();
      c.restore();
      c.fillStyle="#e9f2fa";
      const offset=len+14/Math.hypot(dx,dy);
      c.fillText(label,x+dx*offset,y+dy*offset);
    }
    c.beginPath();c.fillStyle="#e9f2fa";c.arc(x,y,3,0,pi*2);c.fill();
    if(wide && localized) {
      const projection=project(target,az,el,dist,w,h,focal);
      const [u,v]=projection([pose[0],pose[1],.1]);
      const [a,b]=projection(turn([.35,0,.1],pose));
      const radius=Math.max(13,.38*focal/dist);
      c.save();
      c.translate(u,v);
      c.rotate(Math.atan2(b-v,a-u));
      c.strokeStyle=c.fillStyle=partial?amber:teal;
      c.lineWidth=1.7;
      c.beginPath();c.arc(0,0,radius,0,pi*2);c.stroke();
      c.beginPath();c.moveTo(radius+8,0);c.lineTo(radius-1,5);c.lineTo(radius-1,-5);c.fill();
      c.restore();
    }
    const index=hoveredUnit??pinnedUnit;
    if(index!=null && !gpu.hidden && !wide) {
      const unit=data.units[index], [px,py]=cad.pivots[index];
      const projection=project(target,az,el,dist,w,h,focal);
      const [u,v,depth]=projection(turn([px,py,.10],pose));
      if(depth>.03 && u>0 && v>0 && u<w && v<h) {
        const color=unit.level==="fault"?red:unit.state_fresh?teal:gray;
        const label="U"+unit.unit_id+"   "+fmt(DriveTrace.current(unit),2)+" A";
        const x=clamp(u+(u>w/2?60:-60),60,w-60),y=clamp(v-54,76,h-80);
        c.strokeStyle=c.fillStyle=color;
        c.lineWidth=1.7;
        c.beginPath();c.arc(u,v,5,0,pi*2);c.fill();
        c.beginPath();c.moveTo(u,v);c.lineTo(x,y);c.stroke();
        c.fillStyle="#08121ef5";c.fillRect(x-49,y-13,98,26);
        c.fillStyle=color;c.fillText(label,x,y);
      }
    }
    // Scale at the centre of the viewing volume (screen-parallel segment).
    if(w>=620){
      const size=wide?1:.1, span=focal*size/dist;
      if(span>30 && span<170) {
        const a=28,b=h*.61;
        c.strokeStyle="#d3e0ec";c.lineWidth=1;
        c.beginPath();c.moveTo(a,b-5);c.lineTo(a,b+5);c.moveTo(a,b);c.lineTo(a+span,b);
        c.moveTo(a+span,b-5);c.lineTo(a+span,b+5);c.stroke();
        c.fillText(wide?"1 m":"100 mm",a+span/2,b-14);
      }
    }
  }

  let previousFrame=0;
  function animate(t) {
    if(model && data && (dirty || (t-previousFrame>=15 && !frozen && (transition ||
        (!timeline && t-seen<155 && data.units.some(u=>u.state_fresh && u.state?.wheel_rpm)))))){
      dirty=false;
      draw(t);
      previousFrame=t;
    }
    requestAnimationFrame(animate);
  }
  requestAnimationFrame(animate);

  const tabs=["telemetry","diagnosis","input"];
  function selectTab(name) {
    for(const key of tabs){
      const button=$(key+"Tab");
      button.setAttribute("aria-selected",String(name===key));
      button.tabIndex=name===key?0:-1;
      $(key+"Panel").hidden=name!==key;
    }
    $("diagnosticDialog").scrollTop=0;
    dirty=true;
  }
  tabs.forEach((key,i)=>{
    const button=$(key+"Tab");
    button.onclick=()=>selectTab(key);
    button.onkeydown=e=>{
      if(!["ArrowRight","ArrowLeft"].includes(e.key))return;
      e.preventDefault();
      const name=tabs[(i+(e.key==="ArrowRight"?1:2))%3];
      selectTab(name);$(name+"Tab").focus();
    };
  });

  function openDetails(tab) {
    $("displaySettings").open=false;
    selectTab(tab);
    $("diagnosticDialog").showModal();
    $(tab+"Tab").focus();
  }
  $("stageButton").onclick=$("detailsButton").onclick=()=>openDetails("diagnosis");
  $("opponentButton").onclick=()=>{
    $("displaySettings").open=false;
    const frame=$("opponentFrame");
    if(!frame.hasAttribute("src"))frame.src="/opponent.html";
    $("opponentDialog").showModal();
  };
  $("armLabel").onclick=()=>openDetails("telemetry");
  const menus=[$("displaySettings"),$("events")];
  document.addEventListener("pointerdown",e=>{
    for(const menu of menus)if(menu.open && !menu.contains(e.target))menu.open=false;
  });
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape") {
      for(const menu of menus)if(menu.open){
        menu.open=false;
        menu.querySelector("summary").focus();
      }
    }
    if(!timeline || document.querySelector("dialog[open]") ||
        e.target.closest("button,input,select,summary,#viewport") || e.altKey || e.ctrlKey || e.metaKey)return;
    if(e.code==="Space" && !e.repeat){e.preventDefault();toggle();}
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
      e.preventDefault();stepBy((e.key==="ArrowLeft"?-1:1)*(e.shiftKey?1:.1));
    }
  });

  async function control(action,extra={}) {
    if(!timeline)return;
    const r=await post("/api/replay",{action,id:timeline.id,...extra});
    if(r && timeline?.id===r.id)timeline=r;
  }
  const toggle=()=>control(timeline?.playing?"pause":"play");
  $("play").onclick=toggle;
  $("speed").onchange=e=>control("speed",{speed:+e.target.value});
  $("autoPause").onchange=e=>control("pause_on_anomaly",{enabled:e.target.checked});
  $("prevIncident").onclick=()=>control("jump",{kind:"anomaly",previous:true});
  $("nextIncident").onclick=()=>control("jump",{kind:"anomaly"});
  $("nextState").onclick=()=>control("jump",{kind:"state"});
  $("markerList").onchange=e=>{
    if(e.target.value!=="")seek(+e.target.value);
    $("events").open=false;
    e.target.value="";
  };
  async function seek(time) {
    if(!timeline)return;
    nextSeek=clamp(time,0,timeline.duration_s);
    if(seekBusy)return;
    seekBusy=true;
    try {
      while(nextSeek!=null && timeline){
        inFlightSeek=nextSeek;nextSeek=null;
        await control("seek",{time_s:inFlightSeek});
      }
    } finally {seekBusy=false;inFlightSeek=null;}
  }
  function stepBy(delta) {
    if(timeline)return seek((nextSeek??inFlightSeek??timeline.time_s)+delta);
  }
  $("seek").oninput=e=>{
    if(!timeline)return;
    const time=+e.target.value;
    // Move the playhead straight away. The clock stays attached to the
    // current telemetry until the new snapshot has reached the browser.
    trace.position(time,null);
    $("seek").setAttribute("aria-valuetext",timecode(time));
    seek(time);
  };
  $("prevFrame").onclick=()=>stepBy(-.1);
  $("nextFrame").onclick=()=>stepBy(.1);
  $("seek").onkeydown=e=>{
    if(!timeline||!["ArrowLeft","ArrowRight"].includes(e.key))return;
    e.preventDefault();
    stepBy(e.key==="ArrowRight" ? .1 : -.1);
  };
  const timecode=(s,precise=true)=>{
    const ms=Math.round(s*1000);
    const pad=n=>String(n).padStart(2,"0");
    return pad(Math.floor(ms/60000))+":"+pad(Math.floor(ms/1000)%60)+
      (precise?"."+String(ms%1000).padStart(3,"0"):"");
  };
  const trace=DriveTrace.mount($,timecode);
  function showTime(t,duration) {
    text("clock",timecode(t));
    text("end",timecode(duration));
    trace.position(t,data?.units);
    $("seek").setAttribute("aria-valuetext",timecode(t));
  }
  function ruler() {
    const el=$("ruler"),d=timeline?.duration_s;
    el.replaceChildren();
    if(!d || !el.clientWidth)return;
    const target=d/Math.max(2,Math.floor(el.clientWidth/72));
    const step=[.1,.2,.5,1,2,5,10,15,20,30,60,120,300,600,900,1800,3600].find(t=>t>=target)||target;
    function mark(t) {
      const label=document.createElement("span");
      label.style.left=100*t/d+"%";
      label.textContent=step<1?fmt(t,1)+"s":timecode(t,false);
      el.append(label);
    }
    for(let t=0;t<d-target*.75;t+=step)mark(t);
    mark(d);
  }
  new ResizeObserver(()=>{ruler();trace.paint();}).observe($("wave"));
  function clearMarkers() {
    loadedId=null;
    trace.setData(null);
    $("events").open=false;
    $("events").classList.remove("hasAnomaly");
    $("markerList").replaceChildren();
    $("ticks").replaceChildren();
    $("ruler").replaceChildren();
    for(const id of ["prevIncident","nextIncident","nextState","markerList"])$(id).disabled=true;
  }
  async function scrub(r) {
    $("scrub").hidden=!r;
    $("btnPause").hidden=!!r;
    if(!r){
      if(loadedId)clearMarkers();
      return;
    }
    const label=r.playing?"一時停止":"再生";
    $("play").setAttribute("aria-label",label);
    $("play").title=label;
    $("play").firstElementChild.firstElementChild.setAttribute("href",r.playing?"#pauseIcon":"#playIcon");
    $("btnPause").textContent=r.playing?"一時停止":"再開";
    text("timeWarning",(r.estimated?"時刻補完あり　":"")+(r.truncated?"末尾欠損・一部再生":""));
    $("seek").max=r.duration_s||1;
    if(!seekBusy){
      $("seek").value=r.time_s;
      showTime(r.time_s,r.duration_s);
    }
    $("speed").value=String(r.speed);
    $("autoPause").checked=r.pause_on_anomaly;
    if(loadedId===r.id)return;
    clearMarkers();
    loadedId=r.id;
    ruler();
    const response=await fetch("/api/replay?trace=1",{signal:AbortSignal.timeout(12000)});
    if(!response.ok)throw Error("Replay index");
    const meta=await response.json();
    if(!meta || meta.id!==r.id || meta.id!==loadedId)return;
    trace.setData(meta);
    trace.position(timeline.time_s,data.units);
    $("events").classList.toggle("hasAnomaly",meta.markers.some(m=>m.kind==="anomaly"));
    const list=$("markerList");
    list.add(new Option("遷移・異常 "+meta.markers.length+" 件",""));
    list.disabled=!meta.markers.length;
    $("prevIncident").disabled=$("nextIncident").disabled=!meta.markers.some(m=>m.kind==="anomaly");
    $("nextState").disabled=!meta.markers.some(m=>m.kind==="state");
    for(const m of meta.markers){
      const kind=m.kind==="anomaly"?"異常":"遷移";
      const caption=timecode(m.time_s)+"　"+kind+"　"+m.label;
      list.add(new Option(caption,String(m.time_s)));
      const tick=document.createElement("button");
      tick.title=caption;tick.className=m.kind;
      tick.setAttribute("aria-label",caption);
      tick.style.left=100*m.time_s/(r.duration_s||1)+"%";
      tick.onclick=()=>seek(m.time_s);
      $("ticks").append(tick);
    }
  }
  // Keep the same buttons across polls so focus and touch gestures survive playback.
  const unitRows=[];
  function unitRow(index) {
    const row=document.createElement("tr");
    const cell=()=>{const td=document.createElement("td");row.append(td);return td;};
    const label=cell(),button=document.createElement("button"),marker=document.createElement("i");
    const fault=document.createElement("small");
    button.title="U"+(index+1)+" の位置を機体に表示";
    button.textContent="U"+(index+1);
    button.prepend(marker);
    button.setAttribute("aria-pressed","false");
    button.onclick=()=>{
      pinnedUnit=pinnedUnit===index?null:index;
      unitRows.forEach((u,i)=>u.button.setAttribute("aria-pressed",String(pinnedUnit===i)));
      if(pinnedUnit!==null) {
        if(wide)setView("follow");
        surface.scrollIntoView({block:"nearest"});
      }
      hoveredUnit=null;dirty=true;
    };
    row.onpointerenter=e=>{if(e.pointerType==="mouse"){hoveredUnit=index;dirty=true;}};
    row.onpointerleave=()=>{hoveredUnit=null;dirty=true;};
    label.append(button,fault);
    $("moduleReadings").append(row);
    return {button,marker,fault,steer:cell(),rpm:cell(),current:cell()};
  }
  function render(s,live) {
    // A control response can precede the corresponding telemetry snapshot.
    // Compare to the last *drawn* snapshot, never to the acknowledged cursor.
    const previous=data?.replay;
    if(previous?.id!==s.replay?.id || data?.mode!==s.mode) {
      pinnedUnit=hoveredUnit=nextSeek=inFlightSeek=null;
      unitRows.forEach(u=>u.button.setAttribute("aria-pressed","false"));
    }
    const changed=!s.replay || previous?.id!==s.replay.id || previous?.time_s!==s.replay.time_s ||
      previous?.playing!==s.replay.playing || document.body.classList.contains("sourceLost");
    document.body.classList.remove("sourceLost");
    const now=performance.now();
    transition=playbackTransition(s,now);
    data=s;field=live;seen=now;
    if(timeline && !s.replay)text("btnPause","一時停止");
    timeline=s.replay;
    if(changed || (cad && gpu.hidden && wantCad && !lost)) displayModel();
    header(s);
    scrub(timeline).catch(()=>{if(loadedId===s.replay?.id)clearMarkers();});
    const d=s.diagnosis,f=s.flight,pad=d.input;
    for(const k of ["Request","Stage","Reason","Resume"])text("why"+k,d[k.toLowerCase()]);
    $("whyLine").className=d.blockers.length?(d.blockers[0].priority<=20?"alarm":"wait"):"";
    $("whyLine").hidden=!!timeline && !d.blockers.length && s.overall!=="FAULT";
    $("stageButton").className=s.overall==="FAULT"?"alarm":$("whyLine").className;
    document.body.classList.toggle("isReplay",!!timeline);
    for(const el of document.querySelectorAll("button[data-col]"))el.disabled=!timeline;
    text("diagSummary",[d.request,d.stage,d.reason,d.resume].join("　／　"));
    text("blockCount","("+d.blockers.length+")");
    $("blockCount").classList.toggle("urgent",d.blockers[0]?.priority<=20);
    const list=$("blockers"),offset=list.scrollTop;
    list.replaceChildren();
    for(const b of d.blockers){
      const item=document.createElement("li"),sub=document.createElement("small");
      item.textContent=b.reason;
      if(b.priority<=20)item.className="urgent";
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
    dot("driveDot",s.units.some(u=>u.level==="fault")?"fault":s.units.every(u=>u.state_fresh)?"ok":"");
    for(const [i,u] of s.units.entries()){
      const row=unitRows[i]??=unitRow(i), st=u.state_fresh?u.state:null;
      row.marker.className="dot "+(u.state_fresh?u.level:"");
      row.fault.textContent=u.fault_name?(u.fault_history?" 履歴 ":" ")+u.fault_name:"";
      row.fault.title=row.fault.textContent;
      row.steer.textContent=fmt(st?.steer_deg);
      row.rpm.textContent=fmt(st?.wheel_rpm,0);
      row.current.textContent=fmt(DriveTrace.current(u),2);
    }
    const a=s.central.upper;
    const theta=f.arm?.theta_measured?fmt(a.theta_rad*180/pi)+"°":"未計測";
    const grip=["不明","閉","開"][a?.gripper_state]||"不明";
    text("readTheta",f.arm?theta:"—");
    text("readZ",f.arm?fmt(a.z_m*1000)+" mm":"—");
    text("readR",f.arm?fmt(a.r_m*1000)+" mm":"—");
    text("readGrip",f.arm?grip:"—");
    dot("armDot",f.arm?.theta_measured?"ok":f.arm?"warn":"");
    $("armText").style.color=f.arm?.theta_measured?"":gray;
    text("armText",f.arm?(f.arm.theta_measured?"":"θ 未計測 · 灰色は参考姿勢"):
      timeline?.has_upper===false?"この記録に上半身の実測値はありません":"上半身の姿勢未取得");
  }

  function header(s) {
    const log=s.replay, name=log?.session||"";
    const match=name.match(/^(.+?)_([0-9]{4})([0-9]{2})([0-9]{2})_([0-9]{2})([0-9]{2})([0-9]{2})(?:_|$)/);
    const file=log?.file||s.source_label||"";
    text("recordingName",match?match[1]:file||"ログを選択");
    $("chooseLog").title=[name,file,"ログを選択"].filter(Boolean).join(" / ");
    text("recordingDate",match?match[3]+"/"+match[4]+"　"+match[5]+":"+match[6]+":"+match[7]:"");
    const type=s.mode==="log" && file.includes(".")?file.split(".").pop().toUpperCase():"";
    text("fileType",type);
    $("fileType").hidden=!type;
    const status={indexing:"索引作成中",error:"読込エラー",connecting:"接続中",disconnected:"切断"};
    const mode={demo:"デモ",v3_api:"V3 API",v3_usb:"V3 USB",usb:"V2 USB",idle:"待機",log:"追従"};
    text("feedLabel",log?"リプレイ":frozen?"表示停止":status[s.connection_state]||mode[s.mode]||"待機");
    dot("feedDot",s.connection_state==="error"?"fault":log||s.connection_state==="connected"?"ok":"warn");
    $("feed").title=s.connection_detail||s.connection_state||"";
    text("sourceError",s.connection_state==="error"?s.connection_detail||"監視元の読込エラー":"");
  }
  function disconnect() {
    data=field=timeline=nextSeek=inFlightSeek=transition=null;
    unitRows.length=0;
    clearMarkers();
    displayModel();
    ctx.clearRect(0,0,canvas.width,canvas.height);
    for(const id of ["gizmo","miniMap","bearings","traces"]){
      const cv=$(id);
      cv.getContext("2d").clearRect(0,0,cv.width,cv.height);
    }
    document.body.classList.add("sourceLost");
    document.body.classList.remove("isReplay");
    $("scrub").hidden=true;
    $("whyLine").hidden=false;
    $("whyLine").className="alarm";
    $("stageButton").className="alarm";
    if($("diagnosticDialog").open)$("diagnosticDialog").close();
    $("overallBadge").className="overall-badge overall-IDLE";
    text("overallBadge","通信途絶");
    text("feedLabel","通信途絶");dot("feedDot","fault");
    $("fileType").hidden=true;
    text("recordingName","ログを選択");
    text("recordingDate","");
    text("btnPause","一時停止");
    text("whyRequest","—");
    text("whyStage","状態不明");
    text("whyReason","監視通信が途絶");
    text("whyResume","最新データを確認");
    for(const id of ["blockCount","blockers","inspectionNotes","badges","padText","lastEdge","armText",
      "moduleReadings","cameraNote","op","reason","enable","peers","control","alertStrip","sourceError",
      "readTheta","readZ","readR","readGrip","posX","posY","degrees","poseFrame","poseReport","diagSummary",
      "armLabel","scanInfo","clock","end","timeWarning"])
      $(id).replaceChildren();
  }
  return {render,interval:()=>timeline?.playing?80:200,freeze:v=>{frozen=v;},replaying:()=>!!timeline,toggle,disconnect};
}
