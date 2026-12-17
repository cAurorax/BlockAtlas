const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const origin = process.env.SOCIAL_TEST_URL;
if (!origin) throw Error('Run python -m tests.integration.clients.verify_navigation_ui');

// Keep Chromium's HTTP cache active. Playwright request routing would disable it.
let warm = true;
let hits = 0;
const proxy = http.createServer(async (req, res) => {
  try {
    if (warm && req.url === '/') {
      res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'});
      res.end(fs.readFileSync(path.join(__dirname, '../../../frontend/index.html')));
      return;
    }
    if (req.url === '/static/css/shared/quiet.css') {
      hits++;
      const css = fs.readFileSync(path.join(__dirname, '../../../frontend/css/shared/quiet.css'), 'utf8');
      res.writeHead(200, {'Content-Type': 'text/css', 'Cache-Control': 'public,max-age=86400'});
      res.end(css + '\n#player-pouch:not([hidden]) {display:flex!important;flex-direction:row!important}');
      return;
    }
    const body = [];
    for await (const chunk of req) body.push(chunk);
    const headers = {};
    for (const key of ['cookie', 'content-type', 'authorization']) {
      if (req.headers[key]) headers[key] = req.headers[key];
    }
    const upstream = await fetch(origin + req.url, {
      method: req.method, headers, body: body.length ? Buffer.concat(body) : undefined
    });
    res.statusCode = upstream.status;
    for (const key of ['set-cookie', 'content-type', 'cache-control']) {
      if (upstream.headers.has(key)) res.setHeader(key, upstream.headers.get(key));
    }
    res.end(Buffer.from(await upstream.arrayBuffer()));
  } catch (error) {
    res.writeHead(502);
    res.end(error.message);
  }
});

(async () => {
  await new Promise(resolve => proxy.listen(0, '127.0.0.1', resolve));
  const url = 'http://127.0.0.1:' + proxy.address().port;
  let browser;
  try {
    browser = await launchBrowser();
    const p = await browser.newPage({viewport: {width: 1150, height: 760}, reducedMotion: 'reduce'});
    await p.goto(url);
    await p.locator('.demo-options summary').click();
    await p.locator('[data-demo=alice]').click();
    await p.locator('#login-form button').click();
    const avatar = p.locator('#account-home');
    const menu = p.locator('#player-pouch');
    const coords = () => menu.locator('button').evaluateAll(buttons =>
      buttons.map(el => ({top: el.offsetTop, left: el.offsetLeft})));
    await avatar.click();
    const old = await coords();
    assert.equal(old[0].top, old[1].top, 'stale CSS reproduced a horizontal menu');
    assert.equal(hits, 1);

    warm = false;
    const stylesheet = p.waitForResponse(r => /\/ui\/[a-f0-9]{16}\/css\/shared\/quiet\.css$/.test(r.url()));
    const page = await p.goto(url);
    assert.equal(page.headers()['cache-control'], 'no-store');
    assert.match((await stylesheet).headers()['cache-control'], /immutable/);
    await avatar.click();
    const fixed = await coords();
    assert.equal(fixed.length, 3);
    assert(fixed.every((row, i) => !i || row.top > fixed[i - 1].top && row.left === fixed[0].left));
    const a = await avatar.boundingBox();
    const m = await menu.boundingBox();
    assert(m.y >= a.y + a.height - 1 && m.x >= 0 && m.x + m.width <= 1150);
    assert.equal(hits, 1);
    console.log('PASS: versioned CSS restores vertical account actions without clearing the session or cache.');
  } finally {
    await browser?.close();
    proxy.closeAllConnections();
    proxy.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
