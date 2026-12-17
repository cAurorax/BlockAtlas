const assert = require('node:assert/strict');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');

const base = process.env.SOCIAL_TEST_URL;
assert.match(base || '', /^http:\/\/127\.0\.0\.1:\d+$/, 'Run via tests.integration.ai.verify_studio_ui');
const evidence = process.env.ATLAS_UI_EVIDENCE;

async function capture(page, name) {
  if (evidence) await page.screenshot({path: path.join(evidence, 'studio-' + name + '.png')});
}

async function openTools(page) {
  await page.click('#orb-open');
  await page.click('#orb-tools');
  await page.waitForSelector('#orb-context-tools [data-upload]');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
}

async function playerFlow(page) {
  await page.goto(base);
  await page.click('.demo-options summary');
  await page.click('[data-demo=alice]');
  await page.click('#login-form button[type=submit]');
  const details = page.locator('article[data-post-id]').filter({hasText: '林场日志'}).locator('[data-pack-details]').first();
  await details.waitFor();
  await capture(page, 'feed');

  await openTools(page);
  await page.keyboard.press('Escape');
  await page.setInputFiles('#orb-file', path.resolve(__dirname, '../../../frontend/images/mod-preview/jei-recipe-gui.png'));
  await page.click('#orb-crop');
  await page.click('.orb-crop [data-ok]');
  await page.locator('.orb-crop').waitFor({state: 'hidden'});
  await page.waitForSelector('#orb-remove');
  await capture(page, 'attachment');
  await page.click('#orb-remove');
  await page.locator('#orb-remove').waitFor({state: 'hidden'});
  await page.click('#orb-hide');

  await details.click();
  const sheet = page.locator('.pack-sheet');
  await sheet.locator('[data-version]').waitFor();
  async function draft() {
    const response = await page.request.get(base + '/api/pack');
    assert.equal(response.status(), 200);
    return response.json();
  }
  const before = await draft();
  await sheet.locator('[data-copy-preset]').click();
  const message = sheet.locator('[data-pack-message]').filter({hasText: '已存为'});
  await message.waitFor();
  const name = (await message.innerText()).match(/「(.+)」/)[1];
  assert.deepEqual(await draft(), before);
  await sheet.locator('[data-close]').click();

  await page.click('#rail-nav [data-view=bench]');
  await page.locator('[data-preset-load]').filter({hasText: name}).click();
  await page.locator('#pack-last').filter({hasText: name}).waitFor();
  assert(Array.isArray(before.mods));
  assert(!before.mods.includes('fallingtree'));
  assert((await draft()).mods.includes('fallingtree'));
  await page.click('[data-op=undo]');
  await page.locator('#pack-last').filter({hasText: '已撤销'}).waitFor();
  assert.deepEqual((await draft()).mods, before.mods);
  assert.equal(await page.locator('#quick').count(), 0);
}

async function adminFlow(page) {
  await page.goto(base + '/admin#library');
  await page.click('[data-demo=admin]');
  await page.click('#login button[type=submit]');
  await page.waitForSelector('#ops-nav [data-view=reports]');
  await page.waitForSelector('#content:not([aria-busy]) h1');
  assert.equal(new URL(page.url()).hash, '#dashboard');
  assert.equal(await page.locator('[data-view=library],[data-to=library],#import,[data-editres]').count(), 0);
  assert.doesNotMatch(await page.innerText('#root'), /资源管理|已收录\s*Mod|举报证据摘要/);
  assert.deepEqual(await page.locator('.stats .stat').evaluateAll(cards => cards.map(c => c.dataset.to)),
    ['users', 'manage', 'reports']);
  await capture(page, 'admin');
  for (const width of [860, 570, 390, 320, 1440]) {
    await page.setViewportSize({width, height: 960});
    const fits = await page.locator('.stats .stat').evaluateAll(cards =>
      document.body.scrollWidth <= innerWidth && cards.every(card =>
        card.offsetTop === cards[0].offsetTop && card.scrollWidth <= card.clientWidth));
    assert(fits, 'Dashboard should keep three cards on one row at ' + width);
  }
  for (const name of ['manage', 'users', 'reports', 'words', 'audit', 'settings']) {
    const button = page.locator('#ops-nav [data-view=' + name + ']');
    const label = (await button.innerText()).trim();
    await button.click();
    await page.waitForSelector('#ops-nav [aria-current=page][data-view=' + name + ']');
    await page.locator('#content:not([aria-busy]) h1').filter({hasText: label}).waitFor();
  }
}

(async () => {
  const browser = await launchBrowser();
  try {
    const ctx = await browser.newContext({viewport: {width: 1440, height: 960}, serviceWorkers: 'block'});
    await ctx.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
    ctx.setDefaultTimeout(8000);
    const errors = [];
    ctx.on('page', page => page.on('pageerror', e => errors.push(e.message)));
    const player = await ctx.newPage();
    await playerFlow(player);
    await adminFlow(await ctx.newPage());
    await player.setViewportSize({width: 390, height: 844});
    await openTools(player);
    assert.deepEqual(errors, []);
    console.log('PASS studio player, image crop, preset copy/load/undo, admin navigation and mobile layout');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
