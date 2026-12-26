// Optional offline smoke test. Run after generating the portable review.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { mkdir } = require("node:fs/promises");
const [report, screenshots] = process.argv.slice(2);
if (!report) throw Error("node check-review.cjs <index.html> [screenshot-directory]");

async function checkOpponent(page, report, width) {
  const board = path.join(path.dirname(path.resolve(report)), "opponent.html");
  await page.goto(pathToFileURL(board).href);
  let lastClick;
  const click = async name => {
    const control=page.getByRole("button", {name, exact:true});
    await control.scrollIntoViewIfNeeded({timeout:3000});
    const b=await control.boundingBox(),x=b.x+b.width/2,y=b.y+b.height/2;
    // Distinct intended choices can occupy the same location on successive
    // sheets. The separate touch test exercises actual double taps there.
    const delay=lastClick&&Math.hypot(lastClick.x-x,lastClick.y-y)<16?300:0;
    await control.click({timeout:3000,delay});lastClick={x,y};
  };
  const press = async name => {
    if(["かごずれ","作業失敗","新しい試合","盤面に戻る","一覧入力"].includes(name))await click("メニュー");
    await click(name);
  };
  const phases = () => page.locator(".key[aria-pressed=true]").allTextContents();
  assert.equal(await page.locator(".key:visible").count(),0);
  assert.equal(await page.locator(".piece:visible").count(),4);
  assert.deepEqual(await phases(),[]);
  const target = () => page.locator("#target").textContent();
  assert.equal(await target(),"T3 確認");
  await press("T2 相手の動き");await press("退出");
  assert.equal(await page.locator(".phase").nth(1).textContent(),"退出");
  const piece=page.locator(".piece").nth(1);
  const rail=await page.locator(".track").nth(1).boundingBox();
  const {x,y,width:w,height:h}=await piece.boundingBox();
  const drag=async(dx,dy)=>{
    await page.mouse.move(x+w/2,y+h/2);
    await page.mouse.down();
    await page.mouse.move(x+w/2+dx,y+h/2+dy,{steps:5});
    await page.mouse.up();
  };
  for(const [dx,dy] of [[15,0],[-.38*rail.width,rail.height]]){
    await drag(dx,dy);
    assert.equal(await piece.getAttribute("data-front"),"0");
    assert.equal(await page.locator("#panel").isVisible(),false);
  }
  await drag(-.38*rail.width,0);
  assert.equal(await target(),"T2 奪還");
  await page.reload();
  assert.equal(await piece.getAttribute("data-dock"),"0");
  await press("直前を取消");
  assert.equal(await piece.getAttribute("data-front"),"0");
  await press("直前を取消");
  assert.deepEqual(await phases(),[]);
  await press("相手の狙い"); await press("T3");
  assert.equal(await target(),"T4 確認");
  assert.equal(await page.locator(".lane[data-intent=true]").count(),1);
  assert.deepEqual(await phases(),[]);
  await press("狙い T3"); await press("T1");
  assert.equal(await target(),"T3 確認");
  assert.equal(await page.locator(".lane[data-intent=true]").count(),1);
  await press("狙い T1"); await press("狙いを解除");
  assert.equal(await page.locator(".lane[data-intent=true]").count(),0);
  await press("直前を取消");
  assert.equal(await page.locator("#intent").textContent(),"狙い T1");
  await press("一覧入力");
  assert.equal(await page.locator(".key:visible").count(),28);
  await press("第2トレンチ 搭載");
  assert.equal(await page.locator("#intent").textContent(),"相手の狙い");
  await press("作業失敗"); await press("フロント搭載");
  await press("かごずれ"); await press("T2"); await press("第4側");
  assert.deepEqual(await phases(),["搭載"]);
  assert.equal(await page.locator(".lane small").nth(1).textContent(),"ずれ 第4側");
  await press("第2トレンチ 接地"); await press("第2トレンチ 手離れ");
  await press("第2トレンチ 退出中");
  await press("直前を取消");
  assert.deepEqual(await phases(),["手離れ"]);
  await press("履歴・訂正");
  await page.locator("#list li").filter({hasText:"T2　退出中"}).getByRole("button",{name:"復元"}).click();
  await press("閉じる");
  await page.reload();
  assert.deepEqual(await phases(),["退出中"]);
  await press("新しい試合"); await press("現在の試合に戻る");
  await press("T2 相手の動き"); await press("退出");
  assert.deepEqual(await phases(),["退出"]);
  assert.equal(await target(),"T2 確認");
  await press("かごずれ"); await press("T2"); await press("定位置");
  await press("T2 かご位置"); await press("相手得点");
  assert.equal(await target(),"T2 奪還");
  assert.equal(await page.locator("#estimate").textContent(),"約27秒");
  await press("自機設定");
  const setup=page.locator("#selfForm select");
  await setup.nth(0).selectOption("1");
  await setup.nth(2).selectOption("2");
  await page.locator("#selfForm input[type=number]").fill("21");
  await press("設定を反映");
  // Physical red end stays in place when correcting the team.
  assert.equal(await piece.getAttribute("data-dock"),"0");
  assert.equal(await piece.getAttribute("data-front"),"3");
  await press("T2 かご位置"); await press("相手得点");
  assert.equal(await target(),"T2 奪還");
  assert.equal(await piece.getAttribute("data-dock"),"2");
  assert.equal(await page.locator("#estimate").textContent(),"約20秒");
  await press("かごずれ"); await press("T2"); await press("方向不明");
  assert.equal(await target(),"見送り");
  await press("直前を取消");
  assert.equal(await target(),"T2 奪還");
  await press("提案の理由と各列の状況");
  assert.equal(await page.locator(".laneReason").count(),4);
  await press("閉じる");
  await press("自機設定"); await setup.nth(1).selectOption("2");
  await page.locator("#selfForm input[type=number]").fill("10"); await press("設定を反映");
  assert.equal(await target(),"T2 持上げ");
  assert.equal(await page.locator("#estimate").textContent(),"約8秒");
  await press("自機設定"); await page.locator("#selfForm input[type=number]").fill("7"); await press("設定を反映");
  assert.match(await page.locator("#basis").textContent(),/時間勝負/);
  await press("自機設定"); await page.locator("#selfForm input[type=number]").fill("6"); await press("設定を反映");
  assert.equal(await target(),"見送り");
  await press("T2 相手の動き"); await press("搭載");
  await press("自機設定"); await setup.nth(1).selectOption("6"); await press("設定を反映");
  assert.equal(await target(),"T2 退出優先");
  await page.reload();
  assert.equal(await target(),"T2 退出優先");
  await press("新しい試合"); await press("試合 2 を開始");
  assert.deepEqual(await phases(),[]);
  assert.equal(await target(),"T3 確認");
  await press("T3 相手の動き");await press("進入");
  // Some browsers isolate local files from persistent storage on reload.
  await page.evaluate(() => localStorage.removeItem("swerve.opponent.v1"));
  await page.reload();
  assert.equal(await page.locator("#storage").textContent(),"一時記録");
  assert.deepEqual(await phases(),["進入"]);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
}

async function checkOffsets(page, report, width) {
  const diagram = path.join(path.dirname(path.resolve(report)), "offsets.html");
  await page.goto(pathToFileURL(diagram).href);
  const element = id => page.locator("#"+id);
  const text = id => element(id).textContent();
  const pick = (key, value) => page.locator('[data-'+key+'="'+value+'"]').click({timeout:3000});
  assert.match(await text("verdict"),/経路候補/);
  assert.equal(await text("gap"),"33.5 mm");
  assert.equal(await text("angle"),"27.4°");
  assert.equal(await text("extra"),"+1.6 秒");
  await pick("method",1); assert.match(await text("verdict"),/木枠余裕不足/);
  await pick("method",0); assert.match(await text("verdict"),/把持条件外/);
  assert.equal(await text("extra"),"—");
  await pick("method",2);
  await element("along").selectOption("-45");
  assert.match(await text("verdict"),/余裕不足/);
  await element("tolerance").selectOption("2");
  for(let i=0;i<3;i++) await element("across").press("ArrowRight");
  assert.match(await text("amount"),/325/);
  assert.match(await text("verdict"),/経路候補/);
  assert.equal(await text("gap"),"7.5 mm");
  await pick("side",1); await pick("lane",4);
  await element("along").selectOption("2600");
  await element("across").press("Home");
  assert.match(await text("verdict"),/余裕不足/);
  assert.match(await text("amount"),/第4側/);
  for(let i=0;i<2;i++) await element("across").press("ArrowRight");
  assert.match(await text("verdict"),/青・第4.*経路候補.*途中置き/);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
}


async function check() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || undefined,
    headless: true,
  });
  try {
    if (screenshots) await mkdir(screenshots, { recursive: true });
    const expected = [
      [60,35],[35,60],[100,0],[0,100],[110,0],[0,110],[110,0],[55,0],
      [60,55],[35,60],[50,60],[70,35],[35,60],[10,85],[35,30],[95,0],[10,55],[35,30]
    ];
    for (const width of [1340, 760, 390, 320]) {
      const page = await browser.newPage({viewport:{width,height:width > 820 ? 910 : 844}});
      const errors = [];
      page.on("pageerror",e => errors.push(e.message));
      page.on("request",r => { if(!r.url().startsWith("file://")) errors.push(r.url()); });
      const locator = id => page.locator("#" + id);
      const get = id => locator(id).textContent();
      const click = id => locator(id).click({timeout: 3000});
      const fits = async () => {
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        assert.equal(await page.evaluate(() => document.body.innerText.includes("undefined")),false);
      };
      await page.goto(pathToFileURL(path.resolve(report)).href);
      assert.deepEqual(errors, []);
      assert.equal(await page.locator("#scenario option").count(), expected.length);
      await fits();
      if (screenshots) await page.screenshot({path:path.join(screenshots,"review-"+width+".png"),fullPage:true});
      const before = await get("now");
      await click("swap");
      assert.equal(await get("now"),before);
      assert.equal(await locator("scenario").inputValue(),"17");
      await click("swap");
      await click("play");
      await page.waitForTimeout(250);
      await click("play");
      assert.notEqual(await get("now"),before);
      for (const [idx,score] of expected.entries()) {
        await locator("scenario").selectOption(String(idx));
        await click("home");
        assert.equal(await get("now"),"00:00.0");
        await click("end");
        assert.deepEqual([Number(await get("rScore")), Number(await get("bScore"))],score);
        await fits();
        await page.locator("#jumps button").first().click({timeout:3000});
        assert.ok(await page.locator("#events button:visible").count()>0);
      }
      for (const [id,count] of Object.entries({encounter:10,encounterFast:10,limits:12,opponents:8,strategies:10,races:10,measured:10})) {
        await click(id);
        assert.equal(await page.locator("#compare .bar").count(),count);
        await fits();
      }
      assert.equal(await get("duration"),"16 秒");
      assert.match(await get("chances"),/82.9%/);
      for (const key of ["fast","recorded","cap35"]) {
        await locator("profile").selectOption(key);
        for (const target of ["0","1"]) {
          await locator("target").selectOption(target);
          await locator("seconds").press("Home");
          assert.equal((await get("chances")).match(/0\.0%/g).length,3);
          await locator("seconds").press("End");
          assert.match(await get("chances"),key==="cap35"?/90\.5%/:/90\.7%/);
        }
      }
      await fits();
      await checkOpponent(page,report,width);
      await checkOffsets(page,report,width);
      assert.deepEqual(errors, []);
      console.log("OK",width,"px",expected.length,"cases, 7 comparisons, 6 drills");
      await page.close();
    }
  } finally { await browser.close(); }
}
check().catch(e => { console.error(e); process.exitCode = 1; });
