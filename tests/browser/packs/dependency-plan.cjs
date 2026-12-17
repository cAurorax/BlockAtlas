const assert = require('node:assert/strict');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;

(async () => {
  const browser = await launchBrowser();
  const page = await browser.newPage({viewport:{width:1366,height:840}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(9000);
  const draft = async () => (await page.request.get(url + '/api/pack')).json();
  try {
    await page.goto(url);
    await page.click('.demo-options summary');
    await page.click('[data-demo=alice]');
    await page.click('#login-form button');
    await page.waitForSelector('#rail-nav',{state:'attached'});
    if (!await page.isVisible('#rail-nav [data-view=bench]')) await page.click('#rail-toggle');
    await page.click('#rail-nav [data-view=bench]');
    await page.click('#conflict-map');
    await page.click('#resolve-versions');
    await page.waitForSelector('#apply-versions');
    assert.match(await page.innerText('#dependency-decision'), /1 → 2/);
    await page.click('#cancel-versions');
    assert.equal((await draft()).pins['demo-addon'].id,'a1');
    await page.click('#resolve-versions');
    const [applied] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/api/pack/dependencies/apply') && r.request().method() === 'POST'),
      page.click('#apply-versions'),
    ]);
    assert.equal(applied.ok(), true);
    await page.waitForSelector('#apply-versions', {state:'detached'});
    const changed = await draft();
    assert.equal(changed.pins['demo-addon'].id,'a2');
    assert.deepEqual(changed.locks,['demo-lib']);
    await page.click('#close-modal');
    await Promise.all([page.waitForResponse(r => r.url().endsWith('/api/pack/action')), page.click('[data-op=undo]')]);
    assert.equal((await draft()).pins['demo-addon'].id,'a1');
    assert.deepEqual(errors,[]);
    console.log('PASS generic dependency plan, cancel, apply, locks and undo');
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e); process.exitCode = 1;});
