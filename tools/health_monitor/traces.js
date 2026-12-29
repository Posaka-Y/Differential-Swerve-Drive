/* Replay-only overview. The exact readouts and dots always use /api/state. */
"use strict";
const DriveTrace = (() => {
  const channels = [
    {name:"舵角", unit:"°", step:90, digits:1},
    {name:"輪速", unit:"rpm", step:50, digits:0},
    {name:"電流指令", unit:"A", step:2, digits:2},
  ];

  function current(unit) {
    if(!unit?.diag_fresh)return null;
    if(unit.total_current_a!==undefined)return unit.total_current_a;
    const diag=unit.diag;
    if(diag?.total_current_a!==undefined)return diag.total_current_a;
    const a=diag?.m1_current_a, b=diag?.m2_current_a;
    return Number.isFinite(a)&&Number.isFinite(b)?Math.abs(a)+Math.abs(b):null;
  }

  function bounds(rows, channel) {
    const {step} = channels[channel];
    let min=0, max=0, valid=false;
    for(const sample of rows) {
      for(let i=1;i<=3;i++) {
        const v=sample[i][channel];
        if(!Number.isFinite(v))continue;
        min=Math.min(min,v);max=Math.max(max,v);valid=true;
      }
    }
    if(!valid)return null;
    min=Math.floor(min/step)*step;
    max=Math.ceil(max/step)*step;
    if(max===min)max=step;
    if(channel===1){max=Math.max(-min,max);min=-max;}
    return {min,max};
  }

  function atOrBefore(rows, time, gap) {
    let l=0,h=rows.length;
    while(l<h){
      const mid=(l+h)>>1;
      if(rows[mid][0]<=time)l=mid+1;else h=mid;
    }
    if(!l || time-rows[l-1][0]>gap)return null;
    return rows[l-1];
  }

  function mount($, timecode) {
    const cv=$("traces"), ctx=cv.getContext("2d"), wave=$("wave"), hover=$("hoverTime");
    const selectors=Array.from(document.querySelectorAll("button[data-col]"));
    const dots=Array.from($("cursor").children);
    let channel=1, rows=[], duration=0, limits=null, gap=.25, units=null;

    function height(v,i) {
      const q=(limits.max-v)/(limits.max-limits.min);
      return (i+.09+.82*Math.min(1,Math.max(0,q)))/3;
    }
    function position(time, readings) {
      const fraction=duration>0?Math.max(0,Math.min(1,time/duration)):0;
      $("past").style.width=$("cursor").style.left=100*fraction+"%";
      units=readings;
      for(const [i,dot] of dots.entries()) {
        const u=readings?.[i], s=u?.state_fresh?u.state:null;
        const v=[s?.steer_deg,s?.wheel_rpm,current(u)][channel];
        dot.hidden=!limits || !Number.isFinite(v);
        if(!dot.hidden)dot.style.top=100*height(v,i)+"%";
      }
    }
    function paint() {
      const w=cv.clientWidth, h=cv.clientHeight;
      if(!w || !h)return;
      const ratio=Math.min(3,window.devicePixelRatio||1);
      cv.width=Math.round(w*ratio);
      cv.height=Math.round(h*ratio);
      ctx.setTransform(ratio,0,0,ratio,0,0);
      ctx.strokeStyle="#2d3234";ctx.lineWidth=1;
      ctx.beginPath();
      for(const tick of $("ruler").children){
        const x=w*parseFloat(tick.style.left)/100;
        ctx.moveTo(x,0);ctx.lineTo(x,h);
      }
      for(const y of [h/3,h*2/3]){ctx.moveTo(0,y);ctx.lineTo(w,y);}
      ctx.stroke();
      if(!limits || !duration)return;
      for(let i=0;i<3;i++){
        const y=height(0,i)*h;
        ctx.strokeStyle="#414749";ctx.lineWidth=.7;
        ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();
        ctx.beginPath();ctx.lineJoin="round";ctx.lineCap="round";
        let prev=-Infinity;
        for(const sample of rows){
          const t=sample[0], v=sample[i+1][channel];
          if(!Number.isFinite(v)){prev=-Infinity;continue;}
          const x=w*t/duration, y=h*height(v,i);
          if(t-prev>gap) {
            ctx.moveTo(x,y);ctx.lineTo(x,y);
          } else ctx.lineTo(x,y);
          prev=t;
        }
        ctx.lineWidth=w<600?1.3:1.55;ctx.strokeStyle="#c2d0d5";ctx.stroke();
      }
    }
    function select(index) {
      channel=index;
      const spec=channels[index];
      $("channel").value=String(index);
      for(const el of selectors)el.setAttribute("aria-pressed",String(+el.dataset.col===index));
      limits=bounds(rows,index);
      const legend=limits?limits.min+" ～ "+limits.max+" "+spec.unit:"記録なし";
      $("scale").textContent=duration?legend:"";
      $("channel").title=spec.name+"　"+legend;
      cv.setAttribute("aria-label",spec.name+"　"+legend);
      hover.hidden=true;
      paint();position(+$("seek").value,units);
    }
    function setData(meta) {
      rows=meta?.drive_trace||[];
      duration=meta?.duration_s||0;
      gap=Math.max(.25,(meta?.trace_step_s||0)*2);
      if(!meta)units=null;
      select(channel);
    }
    $("channel").onchange=e=>select(+e.target.value);
    for(const b of selectors)b.onclick=()=>select(+b.dataset.col);
    wave.onpointermove=e=>{
      if(!duration || e.pointerType!=="mouse" || e.buttons)return;
      const rect=wave.getBoundingClientRect(),dx=e.clientX-rect.left;
      const time=duration*Math.min(1,Math.max(0,dx/rect.width));
      const sample=atOrBefore(rows,time,gap), spec=channels[channel];
      const values=[1,2,3].map(i=>{
        const value=sample?.[i][channel];
        return "U"+i+" "+(Number.isFinite(value)?value.toFixed(spec.digits):"—");
      });
      hover.textContent=timecode(sample?.[0]??time)+"   "+values.join("  ")+" "+spec.unit;
      hover.hidden=false;
      const edge=Math.min(rect.width,hover.offsetWidth)/2;
      hover.style.left=Math.max(edge,Math.min(rect.width-edge,dx))+"px";
    };
    wave.onpointerleave=wave.onpointerdown=()=>{hover.hidden=true;};
    return {position, setData, paint};
  }
  return {mount,bounds,atOrBefore,current};
})();
if(typeof module!=="undefined")module.exports=DriveTrace;
