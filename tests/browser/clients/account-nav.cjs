const assert = require('node:assert/strict');
const {launchBrowser} = require('../runtime.cjs');
const origin = process.env.SOCIAL_TEST_URL;
if (!origin) throw Error('Run python -m tests.integration.clients.verify_navigation_ui');

async function checkAccount(browser, width) {
  const p = await browser.newPage({viewport: {width, height: 840}, reducedMotion: 'reduce'});
  p.setDefaultTimeout(8000);
  await p.goto(origin);
  await p.locator('.demo-options summary').click();
  await p.locator('[data-demo=alice]').click();
  await p.locator('#login-form button').click();
  await p.locator('.journal').waitFor();
  assert.equal(await p.locator('#quick,.more-pages').count(), 0);
  assert(!await p.locator('#logout').isVisible());
  await p.keyboard.press('Control+k');
  assert.equal(await p.locator('#quick-q').count(), 0);

  if (await p.locator('#rail-toggle').isVisible()) await p.locator('#rail-toggle').click();
  await p.locator('#rail-nav [data-view=friends]').click();
  for (const section of ['friendsFeed', 'friends']) {
    const tab = p.locator('.friends-sections [data-section="' + section + '"]');
    await tab.click();
    await p.locator(section === 'friends' ? '#friend-filter' : '#filter-toggle').waitFor();
    assert.equal(await tab.getAttribute('aria-current'), 'page');
  }

  const avatar = p.locator('#account-home');
  const menu = p.getByRole('group', {name: '账号操作'});
  const anchor = await avatar.boundingBox();
  assert(anchor.x >= 0 && anchor.x + anchor.width <= width);
  await avatar.press('ArrowDown');
  await menu.waitFor();
  assert.equal(await avatar.getAttribute('aria-expanded'), 'true');
  assert.equal(await menu.getByRole('button').count(), 3);
  assert(await menu.locator('[data-section=mine]').evaluate(el => el === document.activeElement));
  await p.keyboard.press('End');
  assert(await menu.locator('#logout').evaluate(el => el === document.activeElement));
  const box = await menu.boundingBox();
  assert(box.y >= anchor.y + anchor.height - 1 && box.x >= 0 && box.x + box.width <= width);
  await p.keyboard.press('Escape');
  assert(!await menu.isVisible());
  assert.equal(await avatar.getAttribute('aria-expanded'), 'false');
  assert(await avatar.evaluate(el => el === document.activeElement));
  await avatar.click();
  await p.locator('#friend-filter').click();
  assert(!await menu.isVisible());

  await avatar.click();
  await menu.locator('[data-section=mine]').click();
  await p.getByRole('heading', {name: '我的发布'}).first().waitFor();
  await avatar.click();
  await menu.locator('[data-section=settings]').click();
  await p.locator('[data-settings=lock]').click();
  await p.locator('#password-form').waitFor();
  await avatar.click();
  await menu.locator('#logout').click();
  await p.locator('#login-form').waitFor();
  await p.close();
}

(async () => {
  const browser = await launchBrowser();
  try {
    for (const width of [1440, 390]) await checkAccount(browser, width);
    console.log('PASS: friend tabs, account keyboard navigation, own posts, settings and logout.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
