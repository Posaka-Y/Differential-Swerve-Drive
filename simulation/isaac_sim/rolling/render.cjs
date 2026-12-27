// Offline CAD film. All requests are fulfilled from the trace and shipped robot.
const fs = require("node:fs"), path = require("node:path");
const {once} = require("node:events");
const {spawn} = require("node:child_process");
const {chromium} = require("playwright");
const [work, out, mode="film"] = process.argv.slice(2);
if (!work || !out) throw Error("node render.cjs WORK OUT.mp4 | WORK DIRECTORY stills");
const monitor = path.resolve(__dirname, "../../../tools/health_monitor");
const strategy = path.resolve(__dirname, "../../match_strategy");
const comparison=fs.existsSync(path.join(work,"paired.json"));
if(comparison && !["film","stills"].includes(mode))throw Error("paired replay requires film or stills");
const moving=comparison||fs.existsSync(path.join(work,"intercept.json"));
const locations = {
  "pickup.mjs": path.join(__dirname, "pickup.mjs"),
  "driveby.mjs": path.join(__dirname, "driveby.mjs"),
  "paired.mjs": path.join(__dirname, "../rolling_rl/paired.mjs"),
  "paired.json": path.join(work, "paired.json"),
  "intercept.json": path.join(work,"intercept.json"),
  "opening.jsonl": path.join(work,"trace.jsonl"),
  "movie.mjs": path.join(strategy, "movie.mjs"),
  "course.json": path.join(strategy, "course.json"),
  "cad.mjs": path.join(monitor, "cad.mjs"),
  "static/three-loader.min.mjs": path.join(monitor, "static/three-loader.min.mjs"),
  "static/robot.glb": path.join(monitor, "static/robot.glb")
};
const shots = mode==="stills" ? ["outward"] : mode==="strip"
  ? ["straight","outward","fast","diagonal","empty","dropped"]
  : ["outward","diagonal","fast","empty","dropped","capped"];
const fps = 30;
async function main(){
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,
    args:["--enable-gpu","--use-gl=angle","--use-angle=gl","--ignore-gpu-blocklist"],headless:true});
  let encoder;
  try {
    const page=await browser.newPage({viewport:{width:1280,height:720}});
    page.on("pageerror",err=>console.error(err.message));
    await page.route("**/*",route=>{
      const u=new URL(route.request().url()), name=u.pathname.slice(1);
      if(u.origin!=="http://offline.invalid") return route.abort();
      if(!name) return route.fulfill({contentType:"text/html",body:'<!doctype html><meta charset="utf-8">'});
      if(/^\d+\.png$/.test(name))
        return route.fulfill({path:path.join(work,"eye/images",name),contentType:"image/png"});
      if(!Object.hasOwn(locations,name))return route.abort();
      return route.fulfill({path:locations[name],contentType:name.endsWith(".mjs")?"text/javascript":"application/octet-stream"});
    });
    await page.goto("http://offline.invalid/");
    const duration=await page.evaluate(async src=>{
      window.draw=await (await import(src)).init();
      return window.draw.duration;
    },comparison?"/paired.mjs":moving?"/driveby.mjs":"/pickup.mjs");
    const frame = async (time,view)=>Buffer.from(await page.evaluate(async args=>await draw(...args),[time,view]),"base64");
    let exit;
    if(mode==="film"||mode==="realtime"){
      encoder=spawn(process.env.FFMPEG||"ffmpeg",["-hide_banner","-loglevel","error","-n","-f","image2pipe",
        "-vcodec","mjpeg","-framerate",String(fps),"-i","-","-an","-vf","scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:v","libx264","-crf","19",
        "-threads","4","-preset","medium","-movflags","+faststart",out],{stdio:["pipe","inherit","inherit"]});
      exit=once(encoder,"exit");
      encoder.stdin.on("error",e=>console.error(e.message));
    } else fs.mkdirSync(out,{recursive:true});
    if(moving){
      if(mode==="stills"){
        for(const t of [.1,4.73,6,8,11,15,17.9,19.4,21.6,24.1,26.2,28.5,31.5,duration]){
          fs.writeFileSync(path.join(out,"at-"+t+".jpg"),await frame(t,"film"));
        }
        fs.writeFileSync(path.join(out,"overview.jpg"),await frame(6.05,"realtime"));
      } else if(mode==="strip"){
        const times=await page.evaluate(()=>draw.times);
        fs.writeFileSync(path.join(out,"times.json"),JSON.stringify(times));
        for(const [i,t] of times.entries()){
          fs.writeFileSync(path.join(out,i+".webp"),await frame(t,"inset"));
        }
      } else{
        const seconds=mode==="realtime"?JSON.parse(fs.readFileSync(locations["intercept.json"])).result.end_s:duration;
        for(let i=0;i<=Math.ceil(seconds*fps);i++){
          const image=await frame(i/fps,mode);
          if(encoder.exitCode!==null)throw Error("ffmpeg stopped");
          if(!encoder.stdin.write(image))await once(encoder.stdin,"drain");
        }
      }
      console.log("drive-by",duration);
    } else for(const [index,name] of shots.entries()){
      const trace=JSON.parse(fs.readFileSync(path.join(work,name+".json"),"utf8"));
      const end=trace.samples.at(-1).t;
      await page.evaluate(payload=>{window.clip=payload},{...trace,index,name,total:shots.length});
      if(mode==="stills"){
        for(let view=0;view<3;view++){
          for(const time of [.1,1.6,3.3]){
            fs.writeFileSync(path.join(out,"test-"+view+"-"+time+".jpg"),await frame(time,view));
          }
        }
      } else if(mode==="strip"){
        for(let i=0;i<=Math.ceil(end*8);i++){
          const image=await frame(Math.min(end,i/8),"inset");
          fs.writeFileSync(path.join(out,name+"-"+i+".webp"),image);
        }
      } else {
        const n=Math.ceil(end*fps*(trace.result.case.slow?1:2));
        for(let i=index===0?-fps*1.5:0;i<=n+fps;i++){
          const image=await frame(Math.max(0,Math.min(i/n,1))*end,i<0?{intro:1+i/(fps*1.5)}:"film");
          if(encoder.exitCode!==null)throw Error("ffmpeg stopped");
          if(!encoder.stdin.write(image)) await once(encoder.stdin,"drain");
        }
      }
      console.log(name,end);
    }
    if(encoder){
      encoder.stdin.end();
      const [code]=await exit;
      if(code)throw Error("ffmpeg exit "+code);
    }
  } finally {
    if(encoder && encoder.exitCode===null) encoder.kill();
    await browser.close();
  }
}
main().catch(err=>{console.error(err);process.exitCode=1});
