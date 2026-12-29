// Real-time view of the sampled CAD and free-body replay. No online dependencies.
import * as T from "./static/three-loader.min.mjs";
import {loadRobot} from "./cad.mjs";

const tau=2*Math.PI, mint="#56e7cb",red="#ff716a",blue="#58a5ff",white="#f4f8fb",gray="#a6b9c8";
const textFont='"Noto Sans CJK JP","Yu Gothic",sans-serif';
const canvas=(w,h)=>Object.assign(document.createElement("canvas"),{width:w,height:h});
const lerp=(a,b,u)=>a.map((v,i)=>v+u*(b[i]-v));
const clip=v=>Math.max(0,Math.min(1,v));
const actions={camp_stow:"キャンプ収納を確認",supply_approach:"補給位置へ移動",pickup:"床球を回収",to_gate:"トレンチ入口へ",presteer:"操舵を合わせる",enter:"後ろ向きに進入",observe_rim:"上縁の観測待ち",pregrasp:"グリッパーを合わせる",grip:"かごを把持",raise:"かごを持ち上げる",transport:"フロント搬送",lower:"ヘッドに設置",release_grip:"グリッパーを開く",stow:"腕を収納",dock:"旋回して投入位置へ",over_front:"吸着口をかごの上へ",front_settle:"球を解放・収納を確認",retract_front:"腕を退避",exit:"トレンチ退出",clear_head:"ヘッドから離脱"};

function mesh(vertices,material){
 const geom=new T.BufferGeometry();
 geom.setAttribute("position",new T.Float32BufferAttribute(vertices,3));
 geom.computeVertexNormals();
 const obj=new T.Mesh(geom,material);
 obj.castShadow=true;obj.receiveShadow=true;
 return obj;
}
function supply(color){
 const xyz=[];
 const p=(i,j)=>{
  const a=tau*i/24,b=(j/15-.5)*Math.PI,r=.0325;
  return [r*Math.cos(a)*Math.cos(b),r*Math.sin(a)*Math.cos(b),r*Math.sin(b)];
 };
 for(let i=0;i<24;i++)for(let j=0;j<15;j++)xyz.push(...p(i,j),...p(i+1,j),...p(i,j+1),...p(i,j+1),...p(i+1,j),...p(i+1,j+1));
 return mesh(xyz,new T.MeshStandardMaterial({color,roughness:.65}));
}
function basket(){
 const group=new T.Group(),xyz=[],lines=[];
 const p=(a,z,inset=0)=>{const r=.1175+.03*z/.35-inset;return [r*Math.cos(a),r*Math.sin(a),z]};
 for(let i=0;i<96;i++){
  const a=tau*i/96,b=tau*(i+1)/96;
  for(const [lo,hi] of [[0,.015],[.342,.35]]){
   xyz.push(...p(a,lo),...p(b,lo),...p(b,hi),...p(a,lo),...p(b,hi),...p(a,hi));
   xyz.push(...p(a,hi),...p(b,hi),...p(b,hi,.006),...p(a,hi),...p(b,hi,.006),...p(a,hi,.006));
  }
  xyz.push(0,0,.011,...p(a,.011),...p(b,.011));
  for(let j=0;j<26;j++){
   const u=.014+.328*j/26,v=.014+.328*(j+1)/26;
   lines.push(...p(a,u),...p(b,v),...p(b,u),...p(a,v));
  }
 }
 group.add(mesh(xyz,new T.MeshStandardMaterial({color:0xb5c4ca,metalness:.36,side:T.DoubleSide})));
 const wire=new T.BufferGeometry();
 wire.setAttribute("position",new T.Float32BufferAttribute(lines,3));
 group.add(new T.LineSegments(wire,new T.LineDashedMaterial({color:0xc1d0dc,transparent:true,opacity:.6,dashSize:1,gapSize:0})));
 return group;
}
export function setup(course,stage,isolate=false){
 const camera=new T.PerspectiveCamera(40,stage.width/stage.height,.035,35);
 camera.up.set(0,0,1);
 const scene=new T.Scene(),renderer=new T.WebGLRenderer({canvas:stage,antialias:true});
 renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFShadowMap;
 const sky=new T.HemisphereLight(0xf4f8ff,0x94a7c7,1.64);
 sky.position.set(0,0,1);
 const sun=new T.DirectionalLight(0xfff7e9,2.1);
 sun.castShadow=true;sun.shadow.mapSize.set(1536,1536);
 Object.assign(sun.shadow.camera,{left:-1.5,right:1.5,top:1.5,bottom:-1.5,near:.1,far:8});
 sun.shadow.normalBias=.0014;sun.shadow.bias=-.00012;
 const back=new T.DirectionalLight(0xc9dcff,1.85);back.position.set(-.4,2,1);
 scene.background=new T.Color(0x111821);scene.fog=new T.FogExp2(scene.background,.088);
 scene.add(sky,sun,sun.target,back);
 const tile=canvas(768,768),ctx=tile.getContext("2d");
 ctx.fillStyle="#254a47";ctx.fillRect(0,0,768,768);ctx.strokeStyle="#b2fff61e";ctx.lineWidth=1.6;
 for(let i=0;i<=5;i++){
   ctx.beginPath();ctx.moveTo(0,768*i/5);ctx.lineTo(768,768*i/5);ctx.moveTo(768*i/5,0);ctx.lineTo(768*i/5,768);ctx.stroke();
 }
 const map=new T.CanvasTexture(tile);map.colorSpace=T.SRGBColorSpace;map.wrapS=map.wrapT=T.RepeatWrapping;
 map.repeat.set(7,6.924);
 const floor=new T.Mesh(new T.PlaneGeometry(7,6.924),new T.MeshStandardMaterial({map,roughness:.87}));
 floor.position.set(3.5,3.462,0);floor.receiveShadow=true;scene.add(floor);
 function box(x,y,X,Y,z,color){
   const obj=new T.Mesh(new T.BoxGeometry(X-x,Y-y,z),new T.MeshStandardMaterial({color}));
   obj.position.set((x+X)/2,(y+Y)/2,z/2);
   obj.castShadow=z>.01;obj.receiveShadow=true;scene.add(obj);
 }
 for(const wall of course.walls)box(...wall,.089,0xb0875b);
 for(const g of course.lanes){
   for(const x of [1.962,2.324,3.481,4.638,5.0])box(x,g.min_y,x+.038,g.max_y,.0005,0xd5ded6);
 }
 for(const [x,y,d,color] of [[.038,3.112,.7,0xd95452],[1.612,3.287,.35,0xe1e7e5],[6.262,3.112,.7,0x528df8],[5.038,3.287,.35,0xe1e7e5]]){
   for(const k of [0,d-.038]){
    box(x,y+k,x+d,y+k+.038,.0006,color);box(x+k,y+.038,x+k+.038,y+d-.038,.0006,color);
   }
 }
 const fronts=course.lanes.map((g,i)=>{const b=basket();b.position.set(3.5,g.y,0);scene.add(b);return b});
 if(isolate) {
   fronts.slice(1).forEach(f=>f.visible=false);
   const own=supply(0xe42830),rival=supply(0x2466f8);
   scene.add(own,rival);
   return {camera,scene,renderer,sun,front:fronts[0],own,rival};
 }
 const camp=basket(),other=basket();other.position.set(5.213,3.462,0);scene.add(camp,other);
 const balls=Object.keys(course.plants).map(()=>supply(0xe42830));
 balls.forEach((v,i)=>{
   const p=course.plants[String(i+1)],o=supply(0x2466f8);o.position.set(7-p[0],p[1],.0325);
   scene.add(v,o);
 });
 return {camera,scene,renderer,sun,fronts,camp,balls};
}

export async function init(){
 const json=async name=>(await fetch(name)).json();
 const [summary,course,raw,glb]=await Promise.all([json("summary.json"),json("course.json"),
   fetch("trace.jsonl").then(r=>r.text()),fetch("static/robot.glb").then(r=>r.arrayBuffer())]);
 const rows=raw.trim().split("\n").map(s=>JSON.parse(s));
 if(!rows[0].balls.Red01)throw Error("Movie expects red team");
 const size=936,stage=canvas(size,720),out=canvas(1280,720),c=out.getContext("2d");
 const {camera,scene,renderer,sun,fronts,camp,balls}=setup(course,stage);
 const robot=await loadRobot(glb,{base_z:.0338,roller_radius:.029,steer_ratio:40/55,r_sum:.24,gripper_open:-.06,
   modules:[60,-60,180].map(deg=>({azimuth:deg*tau/360}))});
 const body=new T.Group();scene.add(body);body.add(robot.root);
 const rec=summary.continuation,finish=rec.time_s;
 const phases=rows.filter((r,i)=>!i||r.phase!==rows[i-1].phase);
 const points=rec.route==="points";
 const segments=points?rec.placements.map(item=>rec.stored.find(v=>v.front===item.front)||
   {front:item.front,ball:"設置",confirmed_s:item.release_s}):rec.stored;
 const starts=[];
 for(const row of phases){
  if(row.phase==="supply_approach"||row.phase==="to_gate"){
   if(!starts.length||row.t_s>segments[starts.length-1].confirmed_s)starts.push(row.t_s);
  }
 }
 if(starts.length!==segments.length)throw Error("Expected one supply approach or gate transit per front");
 const mouths=course.lanes.map(g=>[3.5,g.y,0,0,0,0,1]);
 const wheels=robot.modules.map(()=>({angle:0,spin:0}));
 let prev=null,idx=1,grip=1;
 const f=(s,x,y,size,color=white,bold=500,align="left",mono=false)=>{
   c.fillStyle=color;c.font=bold+" "+size+"px "+(mono?'"DejaVu Sans Mono",monospace':textFont);
   c.textAlign=align;c.textBaseline="middle";c.fillText(s,x,y);
 };
 const line=(x,y,u,v,color,w=1)=>{c.strokeStyle=color;c.lineWidth=w;c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.stroke()};
 const dot=(x,y,r,color)=>{c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,tau);c.fill()};
 function overhead(x,y,yaw,pts,bins){
  c.save();
  c.translate(960,458);c.scale(42,-42);
  c.fillStyle="#193532";c.fillRect(0,0,7,6.924);
  for(const [a,b,u,v] of course.walls){
   c.fillStyle="#adbdbe";c.fillRect(a,b,Math.max(.046,u-a),Math.max(.046,v-b));
  }
  for(const [i,g] of course.lanes.entries()){
    c.fillStyle="#d9535438";c.fillRect(1.962,g.min_y,.40,g.max_y-g.min_y);
    c.fillStyle="#5c9af245";c.fillRect(4.638,g.min_y,.40,g.max_y-g.min_y);
    c.save();c.scale(1/42,-1/42);
    f(String(i+1),112,-42*g.y,14,"#bdcbd1",600,"center");
    c.restore();
  }
  c.strokeStyle="#6ce2cf8f";c.lineWidth=.03;c.beginPath();
  for(let i=Math.max(0,idx-500);i<idx;i+=4)c.lineTo(rows[i].pose[0],rows[i].pose[1]);c.stroke();
  for(const b of bins){dot(b[0],b[1],.163,"#dceaf0");dot(b[0],b[1],.12,"#20333a")}
  for(const p of pts)dot(p[0],p[1],.051,red);
  for(const p of Object.values(course.plants))dot(7-p[0],p[1],.04,blue);
  c.translate(x,y);c.rotate(yaw);c.beginPath();
  for(const v of course.hulls.low)c.lineTo(...v);
  c.closePath();c.fillStyle=mint;c.fill();line(0,0,0,-.39,"#ffffff",.055);
  c.restore();
 }
 function draw(t){
  while(idx<rows.length-1 && rows[idx].t_s<t)idx++;
  while(idx>1 && rows[idx-1].t_s>t)idx--;
  const a=rows[idx-1],b=rows[idx],u=clip((t-a.t_s)/(b.t_s-a.t_s));
  const v=lerp(a.pose,b.pose,u),x=v[0],y=v[1];
  const yaw=a.pose[2]+u*Math.atan2(Math.sin(b.pose[2]-a.pose[2]),Math.cos(b.pose[2]-a.pose[2]));
  const phase=a.phase||"open";
  const step=Math.max(0,starts.filter(x=>x<=t).length-1);
  const pick=segments[step];
  const bins=fronts.map((box,i)=>{
    const q=lerp((a.fronts||mouths)[i],(b.fronts||mouths)[i],u);
    box.position.set(...q.slice(0,3));box.quaternion.set(...q.slice(3)).normalize();return q;
  });
  camp.position.set(...lerp(a.basket,b.basket,u).slice(0,3));
  const pts=balls.map((ball,i)=>{
    const id="Red"+String(i+1).padStart(2,"0");
    const p=lerp(a.balls[id],b.balls[id],u);
    ball.position.set(...p);return p;
  });
  // No measured wheel telemetry: show ideal rolling from successive poses.
  const angle=yaw-tau/4,ca=Math.cos(angle),sa=Math.sin(angle);
  if(prev && Math.abs(t-prev.t)<.1){
    const dx=x-prev.x,dy=y-prev.y,da=Math.atan2(Math.sin(yaw-prev.yaw),Math.cos(yaw-prev.yaw));
    wheels.forEach((wheel,i)=>{
      const p=robot.modules[i].steer.pivot;
      const vx=dx*ca+dy*sa-p.y*da,vy=-dx*sa+dy*ca+p.x*da;
      if(Math.hypot(vx,vy)>.00001){
        let phi=Math.atan2(vy,vx);
        phi+=Math.round((wheel.angle-phi)/Math.PI)*Math.PI;
        wheel.angle=phi;wheel.spin+=(vx*Math.cos(phi)+vy*Math.sin(phi))/.034;
      }
    });
  }
  prev={x,y,yaw,t};
  if(phase==="pregrasp"||phase==="release_grip")grip=2;
  if(phase==="raise"||phase==="stow")grip=1;
  body.position.set(x,y,0);body.rotation.z=angle;
  robot.update(wheels,{theta_rad:v[3],z_m:v[4],r_m:.24-v[5],gripper_state:grip},false);
  const lead=.16+.12*clip((x-2)/.7);
  camera.position.set(x+lead+.34,y-1.65,1.38);
  camera.lookAt(x+lead,y,.22);
  sun.position.set(x-.92,y-1.3,2.5);sun.target.position.set(x,y,0);
  renderer.render(scene,camera);
  c.drawImage(stage,0,0);
  c.fillStyle="#0e141c";c.fillRect(size,0,out.width-size,720);
  f("SWERVE",960,36,18,white,800);f("TRACE",1044,36,18,mint,800);
  f(points?"Z  12/17   /   SIM":"RED   /   SIM",1255,36,14,red,700,"right");
  line(960,59,1255,59,"#3f4e5f");
  f("残り",960,87,15,gray);
  const left=Math.max(0,Math.round(10*(180-t)));
  f(String(Math.floor(left/600)).padStart(2,"0")+":"+String(Math.floor((left%600)/10)).padStart(2,"0")+"."+String(left%10),957,125,46,white,600,"left",true);
  f("1 ×",1255,126,18,mint,600,"right");
  overhead(x,y,yaw,pts,[...bins,[camp.position.x,camp.position.y],[5.213,3.462]]);
  f("キャンプ",960,486,16,gray);
  const stored=summary.releases.filter(e=>e.t_s+.6<=t).length;
  f(stored+" / 4 球",1255,486,17,white,700,"right");
  line(960,506,1255,506,"#334250");
  for(const [i,r] of segments.entries()){
    const done=t>=r.confirmed_s, active=step===i&&t>=starts[0];
    const py=530+34*i;
    dot(966,py,5,done?mint:active?red:"#495462");
    f("第"+r.front+" フロント",982,py,16,done||active?white:gray,600);
    f(r.ball,1112,py,15,done||active?red:gray,500);
    f(done?r.confirmed_s.toFixed(1)+" s":active?"進行中":"—",1255,py,15,done?mint:gray,600,"right");
  }
  f("球・かごは解放後に物理計算",960,674,14,gray);
  f("車体・腕・保持は計画どおりと仮定",960,696,14,gray);
  const shade=c.createLinearGradient(0,532,0,720);
  shade.addColorStop(0,"#09111c00");shade.addColorStop(1,"#08121bf2");c.fillStyle=shade;c.fillRect(0,532,size,188);
  let title=actions[phase]||"キャンプへ4球収納";
  if(t<6.089)title="6球を押し分けて進路を作る";
  if(t>=finish-.0001)title=points?"4本設置・2球収納　100点相当":"ポゼッション条件成立";
  const label=t<starts[0]?"開幕":t>=finish-.0001?"単独試走":("第"+pick.front+"トレンチ");
  f(label,26,617,17,mint,700);
  f(title,25,656,27,white,700);
  f(t.toFixed(2)+" s",size-30,658,21,white,500,"right",true);
  line(27,697,size-27,697,"#647584",4);
  line(27,697,27+t*(size-54)/180,697,mint,4);
  for(const r of segments)dot(27+r.confirmed_s*(size-54)/180,697,5,t>=r.confirmed_s?mint:"#ced7e0");
  return out.toDataURL("image/jpeg",.93).split(",")[1];
 }
 return draw;
}
