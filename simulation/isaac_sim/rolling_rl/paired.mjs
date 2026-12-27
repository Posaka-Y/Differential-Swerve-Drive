// Current-driven red trial, drawn twice from a common clock and camera.
// Each panel uses measured base, joint, wheel and sphere samples.
import * as T from "./static/three-loader.min.mjs";
import {loadRobot} from "./cad.mjs";
import {setup} from "./movie.mjs";

const surface=(width,height)=>Object.assign(document.createElement("canvas"),{width,height});
const mix=(a,b,t)=>a.map((v,i)=>v+t*(b[i]-v));
const dark="#0c1620",text="#f6f8fc",muted="#a4b8ca",mint="#6de5c8",gold="#ffca69";
const labels={acquire:"カメラで捕捉",align:"速度合わせ",descend:"降下",seat:"吸着待ち",probe:"試し上げ",
  lift:"持ち上げ",carried:"保持して旋回",enter:"進入中"};

export async function init(){
  const [data,course,glb]=await Promise.all([fetch("paired.json").then(r=>r.json()),
    fetch("course.json").then(r=>r.json()),fetch("static/robot.glb").then(r=>r.arrayBuffer())]);
  if(data.length!==2||data[0].handoff!==data[1].handoff)throw Error("unpaired clocks");
  const {handoff}=data[0], pass=data.map(r=>r.crossing-handoff), delta=pass[0]-pass[1];
  const output=surface(1280,720),ctx=output.getContext("2d"),stage=surface(612,448);
  const {camera,renderer,scene,sun,balls,camp}=setup(course,stage);
  camp.position.set(1.787,3.462,0);
  const robot=await loadRobot(glb,{base_z:.0338,roller_radius:.029,steer_ratio:40/55,r_sum:.24,gripper_open:-.06,
    modules:[60,-60,180].map(deg=>({azimuth:deg*Math.PI/180}))});
  const body=new T.Group();scene.add(body);body.add(robot.root);
  const wheels=robot.modules.map(()=>({angle:0,spin:0}));
  const gate=new T.Mesh(new T.PlaneGeometry(.014,.924),new T.MeshBasicMaterial({color:0xffce76}));
  gate.position.set(1.962,2.481,.001);scene.add(gate);
  camera.fov=35;camera.near=.025;camera.updateProjectionMatrix();
  const paint=(s,x,y,size,ink=text,weight=500,align="left",mono=false)=>{
    ctx.fillStyle=ink;ctx.textAlign=align;
    ctx.font=weight+" "+size+"px "+(mono?'"DejaVu Sans Mono",monospace':'"Noto Sans CJK JP",sans-serif');
    ctx.fillText(s,x,y);
  };
  const box=(x,y,w,h,color)=>{ctx.fillStyle=color;ctx.fillRect(x,y,w,h)};
  const schedule=[[4.35,6.6,.8],[6.6,10.9,.8],[10.9,pass[1],.5],[pass[1],pass[0]+.25,.20],
                  [pass[0]+.25,13.13,.55]];
  const timeAt=video=>{
    for(const [a,b,rate] of schedule){
      const length=(b-a)/rate;
      if(video<length)return [a+video*rate,rate];
      video-=length;
    }
    return [13.13,0];
  };
  const sample=(trial,t)=>{
    const f=trial.frames;
    const at=Math.min(f.at(-1).t,t),j=Math.min(f.length-2,Math.floor(100*at)),a=f[j],b=f[j+1],u=Math.max(0,Math.min(1,(at-a.t)*100));
    const q=mix(a.pose,b.pose,u);
    const w=a.wheels.map((p,i)=>p.map((v,k)=>{
      const d=b.wheels[i][k]-v;return v+Math.atan2(Math.sin(d),Math.cos(d))*u;
    }));
    return {q,w,balls:a.balls.map((p,i)=>mix(p,b.balls[i],u)),rear:a.rear+(b.rear-a.rear)*u,phase:u>.9999?b.phase:a.phase};
  };
  const draw=async video=>{
    const [t,rate]=timeAt(video);
    const now=t+handoff;
    const [left,right]=data.map(r=>sample(r,t));
    const mid=(left.q[0]+right.q[0])*.5;
    const focus=Math.max(1.06,Math.min(2.12,mid+.13));
    camera.position.set(focus,1.48,2.18);camera.lookAt(focus,2.36,.11);
    sun.position.set(focus-.65,1.1,2.5);sun.target.position.set(focus,2.36,0);
    box(0,0,1280,720,dark);
    paint("SWERVE TRACE",22,44,20,mint,600,"left",true);
    paint("動球回収から第3トレンチへ",211,45,24);
    paint("試合時計",940,44,18,muted);
    paint(now.toFixed(3)+" s",1254,46,30,text,600,"right",true);
    for(const [i,r] of [left,right].entries()){
      const x=20+628*i;
      const color=i?mint:muted;
      body.position.set(r.q[0],r.q[1],0);body.rotation.z=r.q[2]-Math.PI/2;
      for(const [k,module] of robot.modules.entries()){
        const wh=r.w[module.id-1];wheels[k].angle=wh[0]+Math.PI/2;wheels[k].spin=wh[1];
      }
      robot.update(wheels,{theta_rad:r.q[3],z_m:r.q[4],r_m:.24-r.q[5],gripper_state:1},false);
      balls.forEach((ball,j)=>ball.position.set(...r.balls[j]));
      renderer.render(scene,camera);
      ctx.drawImage(stage,x,112);
      box(x,105,612,4,color);
      const passed=t>=pass[i]-1e-7;
      paint(i?"PPO で選んだ経路":"既存の経路",x+4,89,23,color,600);
      paint(passed?"後端が通過":labels[r.phase]||"回収に接近",x+608,89,19,passed?gold:text,500,"right");
      paint(passed?"通過時刻":"後端から入口まで",x+4,604,21,muted);
      paint(passed?data[i].crossing.toFixed(3)+" s":Math.round(-r.rear)+" mm",x+607,605,30,passed?gold:text,600,"right",true);
    }
    box(20,630,1240,3,"#405767");
    box(20,630,(t-4.35)/(13.13-4.35)*1240,3,mint);
    for(const x of pass)box(19+(x-4.35)/(13.13-4.35)*1240,625,2,13,gold);
    paint(rate===0?"停止":rate===1?"等速":rate+" 倍速",23,684,20,text);
    paint("3 輪駆動シム　吸着は仮想拘束",155,684,19,muted);
    paint(t>=pass[0]?delta.toFixed(2)+" 秒短縮":t>=pass[1]?"PPO 側が先に通過":"黄線が入口",1254,686,27,t>=pass[1]?mint:gold,600,"right");
    return output.toDataURL("image/jpeg",.94).split(",")[1];
  };
  draw.duration=schedule.reduce((d,[a,b,r])=>d+(b-a)/r,0)+1.9;
  return draw;
}
