const assert = require('node:assert/strict');
const { launchBrowser } = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Run via tests.integration.clients.verify_web_shell');

(async () => {
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({ reducedMotion: 'reduce' });
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(url + '/#post/1');
    await page.fill('#username', 'alice');
    await page.fill('#password', 'Alice123!');
    await page.click('#login-form button');
    await page.waitForSelector('[data-post-id="1"]');
    assert.match(await page.title(), /帖子详情/);
    const dock = await page.waitForSelector('#account-home');
    const original = await page.waitForSelector('#content');
    await page.keyboard.press('5');
    const friends = await page.waitForSelector('.friends-page');
    assert.equal(await original.evaluate(node => node.isConnected), false);
    const panel = await page.waitForSelector('#friends-body');
    await page.click('[data-section="friendsFeed"]');
    await page.waitForURL('**/#friendsFeed');
    assert.equal(await friends.evaluate(node => node.isConnected), true);
    assert.equal(await panel.evaluate(node => node.isConnected), false);
    assert.equal(await dock.evaluate(node => node.isConnected), true);
    await page.reload();
    await page.waitForSelector('.friends-page');
    assert.match(await page.title(), /好友动态/);
    await page.evaluate(() => { location.hash = 'post/0'; });
    await page.waitForSelector('.portal-hero');
    // Hold two old requests across a real logout/login. A prior 401 cannot
    // clear the new player and a prior 200 cannot repaint that player's data.
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    await page.route('**/api/prior-session/*', async route => {
      await gate;
      const status = Number(route.request().url().split('/').pop());
      await route.fulfill({ status, json: { user: 'alice', detail: 'expired' } });
    });
    const requests = [200, 401].map(code => page.waitForRequest('**/api/prior-session/' + code));
    await page.evaluate(async () => {
      const entry = document.querySelector('script[src$="/js/app.js"]').src;
      const { api } = await import(new URL('./app/player-client.js', entry).href);
      window.priorSessions = Promise.all([200, 401].map(code =>
        api('/prior-session/' + code).then(() => 'returned', error => error.message)));
    });
    await Promise.all(requests);
    await page.click('#account-home');
    await page.click('#logout');
    await page.fill('#username', 'bob');
    await page.fill('#password', 'Bob12345!');
    await page.click('#login-form button');
    await page.waitForSelector('.portal-hero');
    release();
    assert.deepEqual(await page.evaluate(() => window.priorSessions), ['登录账号已切换', '登录账号已切换']);
    // At compact widths the hotbar hides its name, while the DOM still owns the account.
    assert.equal(await page.locator('#account-home .player-name b').textContent(), '林地巡游者');
    const me = await page.request.get(url + '/api/auth/me');
    assert.equal((await me.json()).username, 'bob');
    assert.equal(await page.locator('#login-form').count(), 0);
    assert.deepEqual(errors, []);
    console.log('PASS deep links, hotbar, shell and panel lifetimes, session restore, fallback and delayed replies after account change');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
