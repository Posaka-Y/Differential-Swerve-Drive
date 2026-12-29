// Offline movie export. An isolated Chromium context only receives local files.
const fs=require("node:fs"),path=require("node:path"),{spawn}=require("node:child_process");
const {once}=require("node:events");
const {chromium}=require("playwright");
const [run,out,mode]=process.argv.slice(2);
if(!run||!out)throw Error("node render.cjs RUN OUTPUT [stills]");
const monitor=path.resolve(__dirname,"../../tools/health_monitor");
const summary=JSON.parse(fs.readFileSync(path.join(run,"summary.json")));
if(!summary.success||!summary.continuation?.success)throw Error("Expected a successful full-stage replay");
const files={
 "movie.mjs":path.join(__dirname,"movie.mjs"),
 "offset_movie.mjs":path.join(__dirname,"offset_movie.mjs"),
 "cad.mjs":path.join(monitor,"cad.mjs"),
 "static/three-loader.min.mjs":path.join(monitor,"static/three-loader.min.mjs"),
 "static/robot.glb":path.join(monitor,"static/robot.glb"),
 "course.json":path.join(__dirname,"course.json"),
 "summary.json":path.join(run,"summary.json"),
 "trace.jsonl":path.join(run,"trace.jsonl")
};
const fps=30;
const end=summary.continuation.time_s;
async function runMovie(){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,
   args:["--enable-gpu","--use-gl=angle","--use-angle=gl","--ignore-gpu-blocklist"],headless:true});
 let encoder;
 try{
 const page=await browser.newPage({viewport:{width:1280,height:720}});
 page.on("pageerror",e=>console.error(e.message));
 page.on("console",m=>{if(m.type()!=="log")console.log(m.text().slice(0,240))});
 await page.route("**/*",r=>{
   const u=new URL(r.request().url());
   if(u.origin!=="http://offline.invalid")return r.abort();
   if(u.pathname==="/")return r.fulfill({contentType:"text/html",body:'<!doctype html><meta charset="utf-8"><body></body>'});
   const file=files[u.pathname.slice(1)];
   return file?r.fulfill({path:file,contentType:file.endsWith(".mjs")?"text/javascript":"application/octet-stream"}):r.abort();
 });
 await page.goto("http://offline.invalid/");
 const offset=summary.continuation.route==="offset";
 await page.evaluate(async src=>{window.draw=await (await import(src)).init()},offset?"/offset_movie.mjs":"/movie.mjs");
 const draw=async t=>Buffer.from(await page.evaluate(t=>draw(t),t),"base64");
 if(mode==="stills"){
  for(const at of offset?[0,3.6,4.8,5.55,8.4,13,15.2,17.2]:[.1,9.9,21.1,35,43,48.5,53.6,67,95,120.5,170.042])
   fs.writeFileSync(path.join(out,"test-"+at+".jpg"),await draw(at));
  return;
 }
 encoder=spawn(process.env.FFMPEG||"ffmpeg",["-hide_banner","-loglevel","error","-n","-f","image2pipe","-vcodec","mjpeg","-framerate",String(fps),"-i","-","-an","-vf","scale=out_color_matrix=bt709:out_range=tv,format=yuv420p","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:v","libx264","-crf","21","-threads","5","-preset","veryfast","-movflags","+faststart",out],{stdio:["pipe","inherit","inherit"]});
 const exit=once(encoder,"exit");
 encoder.stdin.on("error",e=>console.error(e.message));
 for(let i=0;i<=Math.ceil(end*fps)+fps*2;i++){
  const frame=await draw(Math.min(i/fps,end));
  if(encoder.exitCode!=null)throw Error("ffmpeg stopped");
  if(!encoder.stdin.write(frame))await once(encoder.stdin,"drain");
  if(i%450===0)console.log(i/fps,"seconds rendered");
 }
 encoder.stdin.end();
 const [code]=await exit;
 if(code)throw Error("ffmpeg "+code);
 } finally{
   if(encoder && encoder.exitCode===null)encoder.kill();
   await browser.close();
 }
}
runMovie().catch(e=>{console.error(e);process.exitCode=1});
