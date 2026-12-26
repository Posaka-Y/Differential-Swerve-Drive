// Optional offline smoke test. Run after generating the portable review.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { mkdir } = require("node:fs/promises");
const [report, screenshots] = process.argv.slice(2);
if (!report) throw Error("node check-review.cjs <index.html> [screenshot-directory]");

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
      assert.deepEqual(errors, []);
      console.log("OK",width,"px",expected.length,"cases, 7 comparisons, 6 drills");
      await page.close();
    }
  } finally { await browser.close(); }
}
check().catch(e => { console.error(e); process.exitCode = 1; });
