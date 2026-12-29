// Two synchronized views. The AK inset is the actual exposure used by measure().
import {setup} from "./movie.mjs";
import {loadRobot} from "./cad.mjs";
import * as T from "./static/three-loader.min.mjs";

const surface=(width,height)=>Object.assign(document.createElement("canvas"),{width,height});
const phase={acquire:"球を識別",align:"速度合わせ",descend:"追いながら降下",seat:"吸着を待つ",
  probe:"試し上げ",lift:"持ち上げ",carried:"保持を確認",skip:"見送り",stop:"動作中止"};
const status={reach:"腕の可動域を越える",arm_clearance:"車体に接近",empty:"床に残った球を検出",
  dropped:"持ち上げ中に脱落",lost:"球を見失った",ambiguous:"同色球が接近"};
const titles={outward:"遠ざかる赤球",diagonal:"斜めに転がる青球",fast:"可動域を越える球",
  empty:"吸着しない場合",dropped:"途中で落ちた場合",capped:"Z・R 上限 35 mm/s"};
const light="#f4f7f9",dim="#acbfcb",mint="#67e4c7",amber="#ffca70",ink="#101b26";
const blend=(a,b,t)=>a.map((v,i)=>v+t*(b[i]-v));
export async function init(){
  const [course,glb]=await Promise.all([fetch("course.json").then(r=>r.json()),
    fetch("static/robot.glb").then(r=>r.arrayBuffer())]);
  const stage=surface(872,552), output=surface(1280,720), ctx=output.getContext("2d");
  const inset=surface(540,216), thumb=inset.getContext("2d");
  const {scene,renderer,camera,sun,front,own,rival}=setup(course,stage,true);
  const robot=await loadRobot(glb,{base_z:.0338,roller_radius:.029,steer_ratio:40/55,r_sum:.24,gripper_open:-.06,
    modules:[60,-60,180].map(deg=>({azimuth:deg*Math.PI/180}))});
  const base=new T.Group();
  scene.add(base);base.add(robot.root);
  front.visible=false;
  const wheels=robot.modules.map(()=>({angle:0,spin:0}));
  sun.position.set(2.1,.25,2.6);sun.target.position.set(1.3,1.9,.1);
  Object.assign(sun.shadow.camera,{left:-.65,right:.65,top:.65,bottom:-.65});
  sun.shadow.camera.updateProjectionMatrix();
  const rgb=new Image();
  const text=(s,x,y,size,color=light,weight=500,align="left",mono=false)=>{
    ctx.fillStyle=color;ctx.textAlign=align;
    ctx.font=weight+" "+size+"px "+(mono?'"DejaVu Sans Mono",monospace':'"Noto Sans CJK JP",sans-serif');
    ctx.fillText(s,x,y);
  };
  const block=(x,y,w,h,c)=>{ctx.fillStyle=c;ctx.fillRect(x,y,w,h)};
  const stat=(key,val,y)=>{
    text(key,914,y,19,dim);text(val,1252,y,24,light,500,"right",true);
  };
  return async (time,mode)=>{
    const {samples,camera:frames,result,index,name,total}=window.clip;
    const {vx,vy,color,fixed,slow}=result.case, failed=["skip","stop"].includes(result.phase);
    const i=Math.min(samples.length-2,Math.floor(time*100)),a=samples[i],b=samples[i+1],
      u=Math.max(0,Math.min(1,(time-a.t)/(b.t-a.t)));
    const sample=u>.99999?b:a;
    const pose=blend(a.pose,b.pose,u),ball=blend(a.ball,b.ball,u),tip=blend(a.tip,b.tip,u);
    const frame=frames.findLast(f=>f.t<=time+1e-8);
    const terminal=["carried","skip","stop"].includes(sample.phase);
    const accent=terminal&&failed?amber:mint;
    const end=samples.at(-1).t;
    const [x,y,yaw]=pose;
    base.position.set(x,y,0);base.rotation.z=yaw-Math.PI/2;
    robot.update(wheels,{theta_rad:pose[3],z_m:pose[4],r_m:.24-pose[5],gripper_state:1},false);
    own.visible=color==="red";rival.visible=!own.visible;
    const sphere=own.visible?own:rival;
    sphere.position.set(...ball);
    // The passive sphere rolls without slip until the simulated attachment.
    const origin=samples[0].ball;
    sphere.rotation.set(-(ball[1]-origin[1])/.0325,(ball[0]-origin[0])/.0325,0);
    const view=typeof mode==="number"?mode:0;
    camera.fov=33;camera.near=.012;camera.updateProjectionMatrix();
    const look=[[1.424,1.90,.117],[1.424,1.90,.117],[1.18,1.90,.26]];
    const eye=[[1.665,1.392,.203],[1.715,2.372,.203],[1.98,.792,.71]];
    const z=mode?.intro??1, zoom=z*z*(3-2*z);
    camera.position.set(...blend(eye[2],eye[view],zoom));camera.lookAt(...blend(look[2],look[view],zoom));
    renderer.render(scene,camera);
    if(rgb.getAttribute("src")!==frame.file){
      rgb.src=frame.file;await rgb.decode();
    }
    if(mode==="inset"){
      thumb.drawImage(stage,68,0,736,552,0,0,288,216);
      thumb.drawImage(rgb,374,0,630,540,288,0,252,216);
      return inset.toDataURL("image/webp",.58).split(",")[1];
    }
    block(0,0,1280,720,ink);
    text("SWERVE TRACE",24,46,20,mint,600,"left",true);
    text("転がる球の回収",218,48,24,light,500);
    text(String(index+1).padStart(2,"0")+" / "+String(total).padStart(2,"0"),904,46,19,dim,500,"left",true);
    text(titles[name],1252,48,25,light,500,"right");
    ctx.drawImage(stage,16,71);
    block(16,71,241,41,"rgba(12,25,35,.84)");
    text(z<1?"CAD   待機姿勢":slow?"CAD 再生    等速":"CAD 再生    0.5 倍速",35,99,18);
    text("手先カメラ  /  合成 RGB",914,98,18,dim);
    // Sensor crop centred on the suction port. Do not draw a synthetic target over it.
    ctx.drawImage(rgb,275,0,800,492,912,114,344,212);
    text(z<1?"車体を固定":phase[sample.phase],914,378,31,accent,600);
    text(terminal&&failed?status[result.reason]:(fixed?"θ 固定   R・Z 追従":"θ・R・Z 追従"),914,413,20,dim);
    block(914,437,338,1,"#364754");
    stat("球の初速",Math.hypot(vx,vy).toFixed(1)+" mm/s",476);
    stat("水平ずれ（真値）",(1000*Math.hypot(tip[0]-ball[0],tip[1]-ball[1])).toFixed(1)+" mm",521);
    stat("球下面の高さ",Math.max(0,1000*(ball[2]-.0325)).toFixed(1)+" mm",566);
    text("時刻",914,610,19,dim);text(time.toFixed(2)+" / "+end.toFixed(2)+" s",1252,610,22,light,500,"right",true);
    block(18,647,1238,5,"#344655");block(18,647,time/end*1238,5,accent);
    for(const [t] of result.events.slice(1,-1))block(17+t/end*1238,643,2,13,light);
    text("車体静止   /   球の転がりは PhysX    ・    Z/R は実機ログで同定",20,694,18,dim);
    text("吸着は仮想拘束   ・   実機未検証",1252,694,18,amber,500,"right");
    return output.toDataURL("image/jpeg",.93).split(",")[1];
  };
}
