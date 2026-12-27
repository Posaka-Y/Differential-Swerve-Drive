// One ball from its initial plant through the opening, interception and trench entry.
import * as T from "./static/three-loader.min.mjs";
import {loadRobot} from "./cad.mjs";
import {setup} from "./movie.mjs";

const surface=(width,height)=>Object.assign(document.createElement("canvas"),{width,height});
const lerp=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
const clip=v=>Math.max(0,Math.min(1,v));
const smooth=u=>clip(u)**2*(3-2*clip(u));
const tau=Math.PI*2;
const ink="#0b151f",light="#f6fafb",dim="#a5baca",teal="#5fe3c7",gold="#ffcd73";
const stages={push:"開幕の押し出し",return:"外枠から戻る球",camp:"キャンプに4球を投入",
  scan:"LiDAR で再発見",approach:"回収カーブへ",acquire:"手先で自色を確認",align:"球に速度を合わせる",
  descend:"旋回しながら降下",seat:"吸着待ち",probe:"試し上げ",lift:"球を持ち上げる",
  carried:"保持を確認",enter:"トレンチ進入"};

export async function init(){
  const [data,course,raw,glb]=await Promise.all([fetch("intercept.json").then(r=>r.json()),
    fetch("course.json").then(r=>r.json()),fetch("opening.jsonl").then(r=>r.text()),
    fetch("static/robot.glb").then(r=>r.arrayBuffer())]);
  const rec=data.result;
  if(!rec?.success||!rec.rgb||!rec.same_stage)throw Error("A completed RGB pickup is required");
  const blue=rec.blue, hand=rec.handoff_s, end=hand+rec.end_s, ballColor=blue?"#69b8ff":"#ff887c";
  const opening=raw.trim().split("\n").map(line=>JSON.parse(line));
  const times=[0,4.45,6.2,8.6,12,20,28,36,hand];
  for(let i=1;i<Math.ceil(rec.end_s*6);i++)times.push(hand+i/6);
  times.push(end);
  const events=[[0,"push"],[rec.rebound_s,"return"],[10.5,"camp"],...rec.events.map(([t,label])=>[t+hand,label])];
  const mirror=p=>[7-p[0],6.924-p[1],...p.slice(2)];
  const name=i=>(blue?"Blue":"Red")+String(blue?(i<=4?i+4:i<=8?i-4:24-i):i).padStart(2,"0");
  const before=opening.slice(0,-1).map(row=>{
    const pose=blue?mirror(row.pose):row.pose;
    if(blue)pose[2]-=Math.PI;
    return {t:row.t_s,pose,balls:Array.from({length:15},(_,k)=>blue?mirror(row.balls[name(k+1)]):row.balls[name(k+1)]),
      basket:blue?mirror(row.basket):row.basket,stored:row.stored.length,held:false};
  });
  const rows=before.concat(data.frames.map(r=>({...r,t:r.t+hand,stored:4})));
  const stage=surface(902,560),output=surface(1280,720),c=output.getContext("2d");
  const inset=surface(428,264),thumb=inset.getContext("2d");
  const {camera,renderer,scene,sun,balls,camp}=setup(course,stage);
  if(blue)for(const ball of balls)ball.material.color.setHex(0x2769f1);
  const robot=await loadRobot(glb,{base_z:.0338,roller_radius:.029,steer_ratio:40/55,r_sum:.24,gripper_open:-.06,
    modules:[60,-60,180].map(deg=>({azimuth:deg*Math.PI/180}))});
  const base=new T.Group();scene.add(base);base.add(robot.root);
  const wheels=robot.modules.map(()=>({angle:0,spin:0}));
  let prev=null,index=1;
  const cameraFrame=new Image();
  const text=(s,x,y,size,color=light,weight=500,align="left",mono=false)=>{
    c.fillStyle=color;c.font=weight+" "+size+"px "+(mono?'"DejaVu Sans Mono",monospace':'"Noto Sans CJK JP",sans-serif');
    c.textAlign=align;c.textBaseline="middle";c.fillText(s,x,y);
  };
  const rect=(x,y,w,h,fill)=>{c.fillStyle=fill;c.fillRect(x,y,w,h)};
  const line=(x,y,u,v,color,w=1)=>{c.strokeStyle=color;c.lineWidth=w;c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.stroke()};
  const dot=(x,y,r,color)=>{c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,tau);c.fill()};
  const stat=(key,value,top)=>{text(key,946,top,18,dim);text(value,1256,top,20,light,500,"right",true)};
  const proj=v=>{
    const r=new T.Vector3(...v).project(camera);
    return [16+(1+r.x)*stage.width/2,72+(1-r.y)*stage.height/2];
  };
  const breaks=[[0,9.,1],[9.,hand,6],[hand,hand+4.5,1],[hand+4.5,hand+8.,.42],[hand+8.,end,1]];
  function clock(movie){
    for(const [a,b,rate] of breaks){
      if(movie<(b-a)/rate)return [a+rate*movie,rate];
      movie-=(b-a)/rate;
    }
    return [end,0];
  }
  function map(pos,pts,active){
    const x0=946,y0=120,w=310,h=218;
    rect(x0,y0,w,h,"#1b3d3d");
    const scale=active?77:46;
    const point=(x,y)=>[x0+24+x*scale,y0+h-9-(y-(active?1.57:0))*scale];
    function seg(a,b,color,lw=1){line(...point(...a),...point(...b),color,lw)}
    c.save();c.beginPath();c.rect(x0,y0,w,h);c.clip();
    for(const [x,y,X,Y] of course.walls){
      const [lx,ty]=point(x,Y),[rx,by]=point(X,y);
      rect(lx,ty,Math.max(1.8,rx-lx),Math.max(1.8,by-ty),"#c8a678");
    }
    for(const f of course.lanes)dot(...point(3.5,f.y),.145*scale,"#c2d4dc");
    const trail=rows.slice(Math.max(0,index-360),index);
    for(let j=2;j<trail.length;j+=2){
      seg(trail[j-2].pose,trail[j].pose,"#57e1c783",2.2);
      if(!trail[j].held)seg(trail[j-2].balls[2],trail[j].balls[2],gold,2);
    }
    const [x,y,yaw]=pos,cs=Math.cos(yaw),sn=Math.sin(yaw);
    c.beginPath();
    for(const [u,v] of course.hulls.low)c.lineTo(...point(x+cs*u-sn*v,y+sn*u+cs*v));
    c.closePath();c.fillStyle="#6cd8ca";c.fill();
    seg([x,y],[x+.28*sn,y-.28*cs],ink,3.5);
    for(const p of pts)dot(...point(...p),2.4,ballColor);
    const target=point(...pts[2]);dot(...target,5.8,gold);dot(...target,3.5,ballColor);
    c.restore();
  }
  const draw=async (time,mode)=>{
    const overview=mode==="realtime";
    const [t,rate]=overview?[Math.min(hand+time,end),1]:mode==="inset"?[time,1]:clock(time);
    while(index<rows.length-1&&rows[index].t<t)index++;
    while(index>1&&rows[index-1].t>t)index--;
    const a=rows[index-1],b=rows[index],u=clip((t-a.t)/(b.t-a.t));
    const sample=u>=.9999?b:a;
    const v=lerp(a.pose,b.pose,u),[x,y,yaw]=v,head=yaw-Math.PI/2;
    const [_,phase]=events.findLast(([stamp])=>t+1e-7>=stamp);
    const cage=lerp(a.basket||before.at(-1).basket,b.basket||before.at(-1).basket,u);
    camp.position.set(...cage.slice(0,3));
    camp.quaternion.set(...cage.slice(3)).normalize();
    if(blue)camp.rotation.z+=Math.PI;
    const pts=balls.map((ball,i)=>{
      const p=lerp(a.balls[i],b.balls[i],u);
      ball.position.set(...p);return p;
    });
    const target=pts[2],local=t-hand;
    const bodySpeed=a.velocity&&b.velocity?Math.hypot(...lerp(a.velocity,b.velocity,u).slice(0,2)):
      Math.hypot(b.pose[0]-a.pose[0],b.pose[1]-a.pose[1])/(b.t-a.t);
    const ballSpeed=a.velocity_ball&&b.velocity_ball&&!b.held?Math.hypot(...lerp(a.velocity_ball,b.velocity_ball,u).slice(0,2)):
      Math.hypot(b.balls[2][0]-a.balls[2][0],b.balls[2][1]-a.balls[2][1])/(b.t-a.t);
    if(a.wheels&&b.wheels){
      wheels.forEach((wh,i)=>{
        const id=robot.modules[i].id-1;
        // PhysX revolute positions wrap. Keep interpolation on the short arc.
        const [steer,spin]=a.wheels[id].map((q,k)=>{
          const d=b.wheels[id][k]-q;
          return q+u*Math.atan2(Math.sin(d),Math.cos(d));
        });
        wh.angle=steer+Math.PI/2;wh.spin=spin;
      });
    }else if(prev&&Math.abs(t-prev.t)<.25){
      const dx=x-prev.x,dy=y-prev.y,da=yaw-prev.yaw,ca=Math.cos(head),sa=Math.sin(head);
      wheels.forEach((wh,i)=>{
        const p=robot.modules[i].steer.pivot;
        const vx=dx*ca+dy*sa-p.y*da,vy=-dx*sa+dy*ca+p.x*da;
        if(Math.hypot(vx,vy)>.000001){
          const angle=Math.atan2(vy,vx);
          wh.angle=angle+Math.PI*Math.round((wh.angle-angle)/Math.PI);
          wh.spin+=(vx*Math.cos(wh.angle)+vy*Math.sin(wh.angle))/.034;
        }
      });
    }
    if(prev&&!sample.held)balls[2].rotation.x-=(target[1]-prev.ball[1])/.0325;
    prev={t,x,y,yaw,ball:target};
    base.position.set(x,y,0);base.rotation.z=head;
    robot.update(wheels,{theta_rad:v[3],z_m:v[4],r_m:.24-v[5],gripper_state:1},false);
    let look,eye;
    if(overview){
      look=[1.49,2.40,.09];eye=[1.49,1.32,2.66];
    }else if(t<9.){
      // Follow the supply all the way to the rebound without losing the chassis.
      const yy=(target[1]+y)/2;
      look=[.85,yy,.10];eye=[2.85,yy-1.75,2.46];
    }else if(local<0){
      look=[1.06,2.62,.08];eye=[3.42,.78,2.84];
    }else{
      const close=smooth((local-3.9)/.85)*(1-smooth((local-7.85)/1.10));
      const hero=[target[0],target[1]+.03,.119];
      const wide=[x*.75+target[0]*.25+.14,y*.75+target[1]*.25,.19];
      look=lerp(wide,hero,close);
      eye=lerp([wide[0]+.32,wide[1]-1.85,1.56],[hero[0]+.065,hero[1]-.64,.247],close);
    }
    camera.fov=39;camera.near=.015;camera.updateProjectionMatrix();camera.position.set(...eye);camera.lookAt(...look);
    sun.position.set(x-.53,y-1.14,2.51);sun.target.position.set(x,y,0);
    renderer.render(scene,camera);
    if(mode==="inset"){
      thumb.drawImage(stage,0,0,inset.width,inset.height);
      return inset.toDataURL("image/webp",.60).split(",")[1];
    }
    rect(0,0,1280,720,ink);c.drawImage(stage,16,72);
    if(overview){
      c.save();c.beginPath();c.rect(16,72,902,560);c.clip();
      const recent=rows.slice(Math.max(before.length,index-400),index);
      for(let j=1;j<recent.length;j+=3){
        const p=recent[j].pose,q=recent[Math.min(j+3,recent.length-1)].pose;
        const u=proj([p[0],p[1],.002]),v=proj([q[0],q[1],.002]);
        if(Math.hypot(p[0]-x,p[1]-y)>.37)line(...u,...v,"#6debd2cf",2.5);
      }
      c.restore();
    }
    const inView=!overview&&local>=4.6&&local<8.45;
    if(!inView){
      const [tx,ty]=proj(target);
      if(tx>32&&tx<900&&ty>88&&ty<615){
        c.strokeStyle=gold;c.lineWidth=2.4;c.beginPath();c.arc(tx,ty,15,0,tau);c.stroke();
        const [bx,by]=proj([x,y,.10]);
        const sign=tx>785?-1:tx<146?1:tx<bx?-1:1;
        const up=ty<146?1:ty>575?-1:ty<by?-1:1;
        line(tx+sign*10,ty+up*10,tx+sign*32,ty+up*32,gold,1.7);
        const xx=tx+sign*32-(sign<0?86:0),yy=ty+up*32;
        rect(xx,yy-14,86,28,"#11202ced");text(rec.target,xx+43,yy,17,gold,600,"center",true);
      }
    }
    text("SWERVE TRACE",20,37,20,teal,600,"left",true);
    text("走行中のピックアップ",215,36,25,light,600);
    text("SIM",908,37,16,dim,600,"right",true);
    text("試合開始から",946,37,18,dim);text(t.toFixed(2)+" s",1256,37,26,light,500,"right",true);
    line(942,69,1256,69,"#344654");
    text(phase==="enter"?(blue?"第2":"第3")+"トレンチへ":stages[phase],946,98,24,teal,600);
    const f=data.camera.findLast(row=>row.t<=local+.0001);
    if(f){
      if(cameraFrame.getAttribute("src")!==f.file){cameraFrame.src=f.file;await cameraFrame.decode()}
      c.drawImage(cameraFrame,295,0,762,536,946,120,310,218);
      text("手先カメラ  /  合成 RGB",946,363,17,dim);
    }else{
      map(v,pts,local>=0);text("コート上の位置",946,363,17,dim);
    }
    stat("車体速度",Math.round(bodySpeed*1000)+" mm/s",405);
    stat(sample.held?"保持球速度":"球速",Math.round(ballSpeed*1000)+" mm/s",449);
    if(a.tip&&b.tip&&local>=4.5){
      const tip=lerp(a.tip,b.tip,u);
      const gap=1000*Math.hypot(tip[0]-target[0],tip[1]-target[1]);
      stat("水平ずれ",gap.toFixed(1)+" mm",493);
    }else stat("キャンプ収納",sample.stored+" / 4",493);
    stat("球下面の高さ",Math.max(0,(target[2]-.0325)*1000).toFixed(1)+" mm",537);
    line(946,564,1256,564,"#344654");
    text(rec.target,946,598,24,ballColor,600,"left",true);
    text(sample.held?"仮想吸着中":t<rec.push_start_s?"初期位置":"床球",1256,598,19,light,500,"right");
    const progress=at=>(at-(overview?hand:0))/(end-(overview?hand:0));
    const xx=16+1240*progress(t);
    line(16,654,1256,654,"#394b5a",4);line(16,654,xx,654,teal,4);
    for(const at of overview?[hand+rec.descent_s,hand+rec.contact_s,hand+rec.raised_s]:[rec.push_start_s,rec.rebound_s,hand,hand+rec.contact_s]){
      const m=16+1240*progress(at);line(m,648,m,660,light,1.4);
    }
    text(rate===0?"進入完了":rate===1?"等速":rate+" 倍速",20,689,18,light,600);
    text(rec.wheel_model?"回収区間　3輪駆動シム  /  Z・R 実機同定":"車体は計画軌道  /  Z・R 実機同定",168,689,18,dim);
    text("吸着は仮想拘束   ・   実機未検証",1256,689,18,gold,500,"right");
    return output.toDataURL("image/jpeg",.93).split(",")[1];
  };
  draw.times=times;
  draw.duration=breaks.reduce((sum,[a,b,r])=>sum+(b-a)/r,0)+1.4;
  return draw;
}
