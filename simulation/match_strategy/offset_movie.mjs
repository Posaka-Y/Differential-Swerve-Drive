// Same shipped CAD and offline renderer as the full match. One measured-centre drill.
import * as T from "./static/three-loader.min.mjs";
import {loadRobot} from "./cad.mjs";
import {setup} from "./movie.mjs";

const mint="#65e1ce", white="#f4f8fb", gray="#a9b9c8", red="#ff897b", amber="#ffca69", blue="#80baff";
const surface=(width,height)=>Object.assign(document.createElement("canvas"),{width,height});
const mix=(a,b,t)=>a.map((value,i)=>value+(b[i]-value)*t);
const bearing=(a,b)=>Math.atan2(Math.sin(a-b),Math.cos(a-b));

export async function init(){
  const [meta,course,raw,glb]=await Promise.all([fetch("summary.json").then(r=>r.json()),
    fetch("course.json").then(r=>r.json()),fetch("trace.jsonl").then(r=>r.text()),
    fetch("static/robot.glb").then(r=>r.arrayBuffer())]);
  const frames=raw.trim().split("\n").map(row=>JSON.parse(row));
  const rec=meta.continuation, finish=rec.time_s, g=course.lanes[0];
  const stage=surface(928,720),output=surface(1280,720),ctx=output.getContext("2d");
  const {camera,renderer,scene,sun,front,own,rival}=setup(course,stage,true);
  const robot=await loadRobot(glb,{base_z:.0338,roller_radius:.029,steer_ratio:40/55,r_sum:.24,gripper_open:-.06,
    modules:[60,-60,180].map(deg=>({azimuth:deg*Math.PI/180}))});
  const body=new T.Group();scene.add(body);body.add(robot.root);
  const wheels=robot.modules.map(()=>({angle:0,spin:0}));
  const font='"Noto Sans CJK JP","Yu Gothic",sans-serif';
  const text=(s,x,y,size,color=white,weight=500,align="left")=>{
    ctx.textAlign=align;ctx.fillStyle=color;ctx.font=weight+" "+size+"px "+font;ctx.fillText(s,x,y);
  };
  const rule=(x,y,x1,y1,ink,w=1)=>{
    ctx.strokeStyle=ink;ctx.lineWidth=w;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x1,y1);ctx.stroke();
  };
  const dot=(x,y,r,c)=>{ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill()};
  let j=1,last;
  return t=>{
    while(j<frames.length-1&&frames[j].t_s<t)j++;
    while(j>1&&frames[j-1].t_s>t)j--;
    const a=frames[j-1],b=frames[j],u=Math.max(0,Math.min((t-a.t_s)/(b.t_s-a.t_s),1));
    const v=mix(a.pose,b.pose,u),p=mix(a.front,b.front,u),ball=mix(a.own,b.own,u),enemy=mix(a.other,b.other,u);
    const [x,y,yaw]=v,head=yaw-Math.PI/2,ca=Math.cos(head),sa=Math.sin(head);
    front.position.set(...p.slice(0,3));front.quaternion.set(...p.slice(3)).normalize();
    own.position.set(...ball);rival.position.set(...enemy);
    if(last&&Math.abs(t-last.t)<.1){
      const dx=x-last.x,dy=y-last.y,da=bearing(yaw,last.yaw);
      wheels.forEach((wh,i)=>{
        const pivot=robot.modules[i].steer.pivot;
        const vx=dx*ca+dy*sa-pivot.y*da,vy=-dx*sa+dy*ca+pivot.x*da;
        if(Math.hypot(vx,vy)>.00001){
          const raw=Math.atan2(vy,vx);
          wh.angle=raw+Math.PI*Math.round((wh.angle-raw)/Math.PI);
          wh.spin+=(vx*Math.cos(wh.angle)+vy*Math.sin(wh.angle))/.034;
        }
      });
    }
    last={t,x,y,yaw};
    body.position.set(x,y,0);body.rotation.z=head;
    robot.update(wheels,{theta_rad:v[3],z_m:v[4],r_m:.24-v[5],gripper_state:t>=rec.lift_start-.30&&t<rec.land+.25?1:2},false);
    const q=Math.max(0,Math.min((t-10)/4,1)),focus=x+.24;
    camera.position.set(focus+.53-q*.90,y-1.5+.20*q,1.62-.28*q);
    camera.lookAt(focus,y+.045,.20);
    sun.position.set(x-.92,y-1.3,2.5);sun.target.position.set(x,y,0);
    renderer.render(scene,camera);
    ctx.fillStyle="#0e171f";ctx.fillRect(0,0,1280,720);
    ctx.drawImage(stage,0,0);
    text("SWERVE",952,39,20,white,800);text("TRACE",1045,39,20,mint,800);
    text("T1   /   RED",1254,37,15,red,700,"right");
    rule(952,60,1254,60,"#3c4b57");
    text("かごの横ずれ",952,99,18,gray);
    const dy=(p[1]-g.y)*1000;
    text((dy>.5?"+":"")+Math.round(dy)+" mm",952,154,43,Math.abs(dy)>10?amber:mint,700);
    text("初期位置　手前45 mm・第1側325 mm",952,193,15,white);
    ctx.save();ctx.translate(952,315);ctx.scale(68,-68);ctx.translate(-.93,0);
    ctx.fillStyle="#193733";ctx.fillRect(.93,-.81,4.50,1.62);
    ctx.fillStyle="#c8a781";ctx.fillRect(.93,.481,4.50,.038);ctx.fillRect(1.962,-.519,3.076,.038);
    ctx.fillStyle="#ea858855";ctx.fillRect(1.962,-.481,.4,.962);
    ctx.fillStyle="#87bfff55";ctx.fillRect(4.638,-.481,.4,.962);
    ctx.globalAlpha=.5;rule(.96,0,5.38,0,gray,.014);ctx.globalAlpha=1;
    dot(p[0],p[1]-g.y,.1475,white);dot(p[0],p[1]-g.y,.117,"#253544");
    dot(enemy[0],enemy[1]-g.y,.044,blue);
    ctx.save();ctx.translate(x,y-g.y);ctx.rotate(yaw);ctx.beginPath();
    for(const xy of course.hulls.low)ctx.lineTo(...xy);
    ctx.closePath();ctx.fillStyle=mint;ctx.fill();ctx.restore();
    rule(x,y-g.y,p[0],p[1]-g.y,amber,.022);
    dot(ball[0],ball[1]-g.y,.044,red);
    ctx.restore();
    text("かごの底と床",952,421,17,gray);text(Math.max(0,Math.round(p[2]*1000))+" mm",1254,421,21,white,700,"right");
    text("把持時の車体角度差",952,467,17,gray);text(rec.yaw_deg.toFixed(1)+"°",1254,467,21,white,700,"right");
    text("外壁とかごのすき間",952,513,17,gray);text(((g.max_y-p[1]-course.rim)*1000).toFixed(1)+" mm",1254,513,21,white,700,"right");
    rule(952,547,1254,547,"#3c4b57");
    text("PhysX　位置確認後の単独試験",952,588,17,mint,700);
    text("相手球と解放後の自色球は自由運動",952,629,15,gray);
    text("車体・腕の追従と水平保持を仮定",952,661,15,gray);
    text("位置誤差なし · 把持力は未検証",952,693,15,gray);
    const shade=ctx.createLinearGradient(0,521,0,720);
    shade.addColorStop(0,"#08101800");shade.addColorStop(1,"#081018f9");
    ctx.fillStyle=shade;ctx.fillRect(0,521,928,199);
    text("第1トレンチ　／　ずらされたフロントの奪還",27,615,17,mint,700);
    text(t>=finish-.0001?"設置・2色の収納を確認":a.label,27,659,28,white,700);
    text(t.toFixed(2)+" s",900,659,21,white,600,"right");
    rule(27,694,900,694,"#667582",4);rule(27,694,27+873*t/finish,694,mint,4);
    return output.toDataURL("image/jpeg",.94).split(",")[1];
  };
}
