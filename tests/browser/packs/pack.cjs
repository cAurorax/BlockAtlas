// Exercise real release resolution and export with a deterministic local model.
const {launchBrowser} = require('../runtime.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = process.env.SOCIAL_TEST_URL;
if (!root) throw Error('Run with python -m tests.verify_all --only pack_ui');
const dir = process.env.ATLAS_UI_EVIDENCE;
if (dir) fs.mkdirSync(dir, {recursive:true});

(async()=>{
  const browser=await launchBrowser();
  try{
    const p=await browser.newPage({viewport:{width:1400,height:920}});
    p.setDefaultTimeout(9000);
    const origin = new URL(root).origin;
    await p.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    await p.goto(root);
    await p.click('.demo-options summary');await p.click('[data-demo=bob]');await p.click('#login-form button[type=submit]');
    await p.click('[data-view=library]');
    await p.fill('#findmod','lithium');
    await p.press('#findmod','Enter');
    await p.click('[data-preview=lithium] .resource-open');
    await p.waitForSelector('.mp-desc');
    if (dir) await p.screenshot({path:path.join(dir,'library.png')});
    await p.click('#mp-back');
    const add=p.locator('[data-quick-add=lithium]');
    const resolving=p.waitForResponse(r=>r.url().endsWith('/api/library/quick-add'));
    let release;
    const paused = new Promise(resolve => { release = resolve; });
    await p.route('**/api/library/quick-add', async route => {
      await paused;
      await route.continue();
    }, {times: 1});
    const started = p.waitForRequest('**/api/library/quick-add');
    await add.click();
    await started;
    // Enter the workbench before Modrinth finishes resolving the release.
    try {
      await p.click('[data-view=bench]');
      await p.waitForSelector('#pack-export');
    } finally {
      release();
    }
    const resolved=await resolving;
    assert.ok(resolved.ok(),'Resolving Lithium failed with HTTP '+resolved.status());
    await p.waitForSelector('[data-op=remove][data-k=lithium]');
    await p.click('#orb-open');
    await p.waitForSelector('#adjust button[type=submit]:enabled');
    assert.equal(await p.innerText('#adjust button[type=submit]'),'发送','This test requires a text model');
    await p.fill('#adjust textarea','加入本地 JEI，锁定 Sodium，给我修改预览');
    await p.click('#adjust button[type=submit]');
    await p.waitForSelector('[data-apply]:enabled');
    assert.ok(await p.isEnabled('[data-op=remove][data-k=sodium]'));
    assert.equal(await p.locator('.packrow [data-k=jei]').count(),0);
    await p.click('[data-apply]');
    await p.waitForSelector('[data-op=unlock][data-k=sodium]');
    await p.waitForSelector('[data-op=remove][data-k=jei]');
    assert.ok(await p.isDisabled('[data-op=remove][data-k=sodium]'));
    await p.click('#orb-hide');
    if (dir) await p.screenshot({path:path.join(dir,'pack.png')});
    await p.click('#pack-export');
    const url=await p.locator('a.download').getAttribute('href');
    const anon=await browser.newPage();
    const out=await anon.request.get(new URL(url,root).href);
    assert.equal(out.status(),200);
    const mrpack=await out.body();
    assert.equal(mrpack.subarray(0,2).toString(),'PK');
    if (dir) fs.writeFileSync(path.join(dir,'test.mrpack'),mrpack);
    await p.click('#close-modal');
    await p.click('[data-op=undo]');
    await p.waitForSelector('[data-op=lock][data-k=sodium]');
    assert.equal(await p.locator('.packrow [data-k=jei]').count(),0);
    await p.click('[data-op=remove][data-k=lithium]');
    await p.waitForSelector('[data-op=remove][data-k=lithium]',{state:'detached'});
    console.log('PASS Modrinth preview, add, multi-action confirmation, locking, undo and anonymous redemption.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
