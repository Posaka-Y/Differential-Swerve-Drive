// Dedicated Chromium touch and cancellation checks for the portable manual board.
// Usage: node check-baskets.cjs path/to/opponent.html [screenshot-directory]
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const fs = require("node:fs");
const [source, screenshots] = process.argv.slice(2);
if (!source) throw Error("Expected opponent.html path or monitor URL");
const online = /^https?:/.test(source);
const target = online ? source : pathToFileURL(path.resolve(source)).href;
const key = "swerve.opponent.v1";

async function check(browser,width,height){
  const context=await browser.newContext({viewport:{width,height},isMobile:width<=900,hasTouch:true,acceptDownloads:true});
  const p=await context.newPage(),cdp=await context.newCDPSession(p);
  const issues=[];
  p.on("pageerror",e=>issues.push(e.message));
  p.on("console",e=>{if(e.type()==="error")issues.push(e.text())});
  await p.route("**/*",r=>{
    const u=new URL(r.request().url());
    if(r.request().method()!=="GET" || u.origin!==new URL(target).origin){
      issues.push(r.request().method()+" "+u.pathname);return r.abort();
    }
    return r.continue();
  });
  const hit=name=>p.getByRole("button",{name,exact:true}).tap({timeout:3000});
  const body=id=>p.locator("#"+id).textContent();
  const note=()=>p.evaluate(key=>JSON.parse(localStorage.getItem(key))?.notes||[],key);
  const picture=async name=>{
    if(screenshots)await p.screenshot({path:path.join(screenshots,name+"-"+width+"x"+height+".png")});
  };
  const assertFit=async()=>{
    const dims=await p.evaluate(()=>[document.documentElement.scrollWidth,document.documentElement.scrollHeight]);
    assert.deepEqual(dims,[width,height]);
  };
  const lane=i=>p.locator(".lane").nth(i-1);
  const piece=i=>lane(i).locator(".piece");
  const dock=i=>piece(i).getAttribute("data-dock");
  const front=i=>piece(i).getAttribute("data-front");
  const point=(x,y,id=1)=>({x,y,id,radiusX:4,radiusY:4,force:.55});
  const touch=(type,...points)=>cdp.send("Input.dispatchTouchEvent",{type:"touch"+type,touchPoints:points});
  const geometry=async i=>{
    const a=await piece(i).boundingBox(),b=await lane(i).locator(".track").boundingBox();
    return {x:a.x+a.width/2,y:a.y+a.height/2,dx:b.width*.38,height:b.height,
            mark:n=>b.x+b.width*(.12+n*.38)};
  };
  const swipe=async(i,to,checkPreview=false)=>{
    const a=await geometry(i),x=a.mark(to),before=await note();
    await touch("Start",point(a.x,a.y));
    await touch("Move",point(a.x+(x-a.x)*.62,a.y+2));
    await touch("Move",point(x,a.y));
    if(checkPreview){
      assert.deepEqual(await note(),before);
      assert.equal(await lane(i).locator(".track").getAttribute("data-target"),String(to));
      await picture("preview");
    }
    await touch("End");
    assert.equal(await dock(i),String(to));
    assert.equal((await note()).length,before.length+1);
    assert.equal(await p.locator("#panel").isVisible(),false);
    assert.equal(await p.locator(".moving").count(),0);
  };
  const untouched=async(f)=>{
    const before=await note();
    await f();
    assert.deepEqual(await note(),before);
    assert.equal(await p.locator(".moving").count(),0);
    assert.equal(await p.locator("#panel").isVisible(),false);
  };
  await p.goto(target);await p.evaluate(()=>document.fonts.ready);
  assert.equal(await p.locator(".piece:visible").count(),4);
  assert.equal(await p.locator(".key:visible").count(),0);
  assert.equal(await front(2),"0");await assertFit();await picture("start");
  const a=await geometry(2);
  const drag=async(points,final="End",start=point(a.x,a.y))=>{
    await touch("Start",start);
    for(const [x,y] of points)await touch("Move",point(x,y));
    await touch(final);
  };
  await untouched(()=>drag([[a.x-21,a.y+2]]));                       // short slip
  await untouched(()=>drag([[a.x+15,a.y+32],[a.mark(2),a.y]]));    // diagonal, then horizontal
  await untouched(()=>drag([[a.mark(2),a.y+a.height],[a.mark(2),a.y]])); // crossed back
  await untouched(()=>drag([[a.mark(0),a.y],[a.x+1,a.y]]));        // changed mind
  await untouched(()=>drag([[a.mark(0),a.y]],"Cancel"));           // OS interruption
  await untouched(()=>drag([[a.mark(2),a.y]],"End",point(a.mark(0),a.y))); // empty track
  await untouched(()=>drag([[width-1,a.y]]));                      // outside the track
  await untouched(async()=>{
    await touch("Start",point(a.x,a.y));
    await touch("Move",point(a.mark(0),a.y));
    await touch("Start",point(a.mark(0),a.y),point(a.x,a.y+a.height,2));
    await touch("End");
  });
  await untouched(async()=>{
    await p.mouse.move(a.x,a.y);await p.mouse.down();await p.mouse.move(a.mark(0),a.y,{steps:5});
    await p.keyboard.press("Escape");await p.mouse.up();
  });
  // A second tap may land on a different control after the sheet opens.
  // No note should be created by either half of that double tap.
  for(const handle of [piece(2),lane(2).locator(".tag")]){
    const pos=await handle.boundingBox();
    const x=pos.x+pos.width/2,y=pos.y+pos.height/2;
    await p.touchscreen.tap(x,y);
    await p.touchscreen.tap(x,y);
    assert.equal(await p.locator("#panel").isVisible(),true);
    assert.deepEqual(await note(),[]);
    await p.keyboard.press("Escape");
    await p.locator("#panel").waitFor({state:"hidden"});
  }
  await hit("T2 かご位置");await hit("閉じる");assert.deepEqual(await note(),[]);
  await hit("T1 相手の動き");await hit("退出中");
  await hit("T2 相手の動き");await hit("退出");
  await hit("T3 相手の動き");await hit("搭載");
  await hit("T4 かご位置");await hit("中央");
  await hit("相手の狙い");await hit("T4");
  await swipe(1,2);
  await swipe(2,0,true);
  assert.equal(await body("target"),"T2 奪還");
  assert.equal(await body("intentText"),"狙い T4");
  assert.deepEqual(await p.locator(".phase").allTextContents(),["退出中","退出","搭載","未入力"]);
  assert.equal((await note()).at(-1).detail,"赤陣");
  await assertFit();await picture("board");
  await p.reload();assert.equal(await dock(2),"0");
  const left=await geometry(2);
  await untouched(()=>drag([[left.x+1.5*left.dx,left.y]],"End",point(left.x,left.y)));
  await swipe(2,1);
  assert.equal(await body("target"),"T2 設置");
  await hit("直前を取消");assert.equal(await dock(2),"0");assert.equal(await body("target"),"T2 奪還");
  await hit("履歴・訂正");await hit("復元");await hit("閉じる");
  assert.equal(await front(2),"1");await swipe(2,0);
  await swipe(2,2);await swipe(2,0);
  await hit("自機設定");await p.locator("#selfForm select").first().selectOption("1");await hit("設定を反映");
  assert.equal(await dock(2),"0");assert.equal(await front(2),"3");
  assert.equal(await body("leftScore"),"自分得点");assert.equal(await body("rightScore"),"相手得点");
  await swipe(2,2);assert.equal(await front(2),"2");
  await hit("T2 かご位置");await hit("途中");assert.equal(await front(2),"4");
  await hit("T2 かご位置");await hit("未確認");assert.equal(await front(2),"0");
  await hit("T3 かご位置");await hit("かごずれ");await hit("方向不明");
  assert.equal(await lane(3).locator(".shiftNote").textContent(),"ずれ 方向不明");
  await hit("メニュー");await hit("一覧入力");assert.equal(await p.locator(".key:visible").count(),28);
  await hit("第1トレンチ 退出");await hit("メニュー");await hit("盤面に戻る");
  assert.equal(await lane(1).locator(".phase").textContent(),"退出");
  await hit("メニュー");await hit("新しい試合");await hit("現在の試合に戻る");
  assert.equal(await body("match"),"試合 1");
  await hit("履歴・訂正");
  const [dl]=await Promise.all([p.waitForEvent("download"),hit("全試合を保存（JSON）")]);
  const exported=JSON.parse(fs.readFileSync(await dl.path()));
  assert.deepEqual(exported.notes,await note());await hit("閉じる");
  await hit("メニュー");await hit("新しい試合");await hit("試合 2 を開始");
  assert.equal(await body("match"),"試合 2");assert.equal(await front(4),"0");
  await piece(1).focus();await p.keyboard.press("Enter");await hit("中央");assert.equal(await front(1),"1");
  assert.deepEqual(issues,[]);await context.close();
  console.log("OK",width,height,"touch, guard paths, both teams, undo/restore, phases, export, keyboard");
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true});
  try{
    if(screenshots)fs.mkdirSync(screenshots,{recursive:true});
    for(const [width,height]of [[851,393],[390,844],[320,640],[1366,768],[740,350]])await check(browser,width,height);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
