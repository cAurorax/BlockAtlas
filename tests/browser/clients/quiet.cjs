const {launchBrowser} = require('../runtime.cjs');
const assert = require('node:assert/strict');
const origin = process.env.SOCIAL_TEST_URL;
if (!origin) throw Error('Run python -m tests.integration.clients.verify_navigation_ui');

(async () => {
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({viewport: {width: 1380, height: 900}, reducedMotion: 'no-preference'});
    await page.goto(origin);
    await page.getByText('使用演示账号', {exact: true}).click();
    await page.locator('[data-demo=alice]').click();
    await page.locator('#login-form button').click();
    await page.waitForSelector('#content[data-arrive] .journal');
    const nav = page.locator('.primary-pages button');
    assert.deepEqual(await nav.evaluateAll(items => items.map(el => el.dataset.view)),
      ['feed', 'library', 'bench', 'launch', 'friends', 'coop', 'worlds']);
    const toggle = page.locator('#filter-toggle');
    const panel = page.locator('#filter-panel');
    assert.equal(await toggle.getAttribute('aria-controls'), 'filter-panel');
    for (const [motion, animation] of [['no-preference', 'arrive'], ['reduce', 'none']]) {
      await page.emulateMedia({reducedMotion: motion});
      assert(!await panel.isVisible());
      assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
      await toggle.click();
      assert(await panel.isVisible());
      assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
      assert.equal(await panel.evaluate(el => getComputedStyle(el).animationName), animation);
      await toggle.click();
    }
    const menu = page.locator('.post-options').first();
    await menu.locator('summary').click();
    assert(await menu.evaluate(el => el.open));
    await page.keyboard.press('Escape');
    assert(!await menu.evaluate(el => el.open));
    console.log('PASS: primary navigation, filter accessibility, motion preference and Escape dismissal.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
