// Only used with the two isolated stores started by verify_services_ui.
const { launchBrowser } = require('../runtime.cjs');
const assert = require('node:assert/strict');

(async () => {
  const browser = await launchBrowser();
  try {
    for (const [mode, baseURL] of [['local', process.env.ATLAS_TEST_LOCAL], ['cloud', process.env.ATLAS_TEST_CLOUD]]) {
      const page = await browser.newPage({ baseURL, viewport: { width: 1366, height: 860 }, reducedMotion: 'reduce' });
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('response', r => {
        if (r.status() >= 500) errors.push([new URL(r.url()).pathname, r.status()]);
      });
      page.setDefaultTimeout(10000);
      await page.goto('/');
      await page.fill('#username', 'device_demo');
      await page.fill('#password', 'Disposable123');
      await page.click('#login-form button');
      await page.waitForSelector('.journal');
      await page.click('[data-view=bench]');
      await page.waitForSelector('#sync-pack-shaders');
      await page.click('[data-view=worlds]');
      if (mode === 'local') {
        await page.waitForSelector('.wa-stats');
        await page.click('[data-action=demo]');
        await page.waitForSelector('[data-world]');
        await page.click('[data-action=shots]');
        await page.waitForSelector('[data-shot] img');
        await page.locator('[data-shot] img').first().evaluate(el => el.decode());
        await page.reload();
        await page.waitForSelector('.wa-stats');
      } else {
        await page.getByText(/请在本机客户端打开/).waitFor();
        assert.equal(await page.locator('.wa-stats').count(), 0);
      }
      assert.deepEqual(errors, []);
      await page.close();
    }
    console.log('PASS standalone cloud UI boundaries and local gateway login, pack, screenshots, reload.');
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error);process.exitCode=1;});
