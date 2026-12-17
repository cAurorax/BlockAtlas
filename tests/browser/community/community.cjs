const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');

const base = process.env.SOCIAL_TEST_URL;
assert.match(base || '', /^http:\/\/127\.0\.0\.1:\d+$/, 'Run python -m tests.verify_all --only community_ui');
const out = process.env.ATLAS_UI_EVIDENCE;
const checks = [];
const errors = [];

async function snapshot(page, name) {
  if (out) await page.screenshot({path: path.join(out, name + '.png')});
}

async function session(browser, user, width = 1440, height = 1050) {
  const context = await browser.newContext({
    viewport: {width, height}, isMobile: width < 500, serviceWorkers: 'block',
  });
  await context.route('**/*', route =>
    new URL(route.request().url()).origin === base ? route.continue() : route.abort());
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on('pageerror', error => errors.push(error.message));
  const admin = user === 'admin';
  await page.goto(admin ? base + '/admin' : base);
  if (!admin) {
    await page.locator('#login-form').waitFor();
    if (user === 'alice' && width > 500) await snapshot(page, 'login');
    await page.click('.demo-options summary');
  }
  await page.click('[data-demo="' + user + '"]');
  await page.click('button[type=submit]');
  await page.locator(admin ? '.stat' : '.journal .post').first().waitFor();
  return page;
}

async function comment(card, text) {
  await card.locator('textarea').fill(text);
  await card.locator('[type=submit]').click();
  await card.locator('.comment-row').filter({hasText: text}).waitFor();
}

async function players(browser) {
  const alice = await session(browser, 'alice');
  await alice.locator('.post img').first().evaluate(img => img.decode());
  await snapshot(alice, 'feed');
  checks.push('演示账号登录并加载动态');
  await alice.click('#filter-toggle');
  await alice.fill('#filter input[name=q]', '林场日志');
  await alice.click('#filter button[type=submit]');
  await alice.locator('#filter-toggle').filter({hasText: '已应用'}).waitFor();
  assert.equal(await alice.locator('.post').count(), 1);
  assert.match(await alice.locator('.post').innerText(), /林场日志/);
  await alice.click('#reset-filter');
  await alice.locator('.post').nth(1).waitFor();
  checks.push('文字筛选支持空日期并可重置');

  const text = '浏览器验收记录 <script>alert(1)</script>';
  await alice.click('#create-post');
  await alice.fill('#post-content', text);
  await alice.fill('#post-tags', '验收');
  await alice.press('#post-tags', 'Enter');
  await alice.fill('#post-tags', '测试');
  await alice.setInputFiles('#post-files', path.resolve(__dirname, '../../../frontend/images/jei-scene.jpg'));
  await alice.getByText('上传完成', {exact: true}).waitFor();
  const posted = alice.waitForResponse(r => r.url() === base + '/api/posts' && r.request().method() === 'POST');
  await alice.click('#save-post');
  const {id} = await (await posted).json();
  const selector = '[data-post-id="' + id + '"]';
  const card = alice.locator(selector);
  await card.getByText(text, {exact: true}).waitFor();
  assert.equal(await card.locator('script').count(), 0);
  checks.push('发布图文并转义脚本字符串');
  await card.locator('.post-options summary').click();
  await card.locator('[data-edit]').click();
  const edited = '浏览器验收记录 已编辑';
  await alice.fill('#post-content', edited);
  await alice.click('#save-post');
  await card.getByText(edited, {exact: true}).waitFor();

  const bob = await session(browser, 'bob');
  const other = bob.locator(selector);
  await other.getByText(edited, {exact: true}).waitFor();
  checks.push('另一账号可见编辑结果');
  await other.locator('[data-star="5"]').click();
  await other.locator('[data-star="5"].on').waitFor();
  await other.locator('[data-comments]').click();
  await comment(other, '浏览器真实评论');
  await bob.context().close();
  await alice.reload();
  await card.locator('.post-score').filter({hasText: '5.0'}).waitFor();
  await card.locator('[data-comments]').click();
  await card.locator('.comment-row').filter({hasText: '浏览器真实评论'}).locator('[data-reply]').click();
  await comment(card, '收到你的评论');
  checks.push('跨账号评分、评论和回复');
  await card.locator('.post-options summary').click();
  await card.locator('[data-delete]').click();
  await alice.click('#confirm');
  await card.waitFor({state: 'detached'});
  checks.push('确认删除动态');
  await alice.click('#rail-nav [data-view=friends]');
  await alice.locator('.friend').filter({hasText: '林地巡游者'}).first().waitFor();
  await alice.locator('.friend').filter({hasText: '红石档案员'}).first().waitFor();
  checks.push('好友与待处理申请');
  await alice.click('#account-home');
  await alice.click('#logout');
  await alice.locator('#login-form').waitFor();
  checks.push('退出后返回登录页');
  await alice.context().close();
}

async function administration(browser) {
  const page = await session(browser, 'admin');
  assert.equal(await page.locator('svg.chart rect').count(), 14);
  await snapshot(page, 'dashboard');
  checks.push('管理员七日统计图');
  await page.click('[data-view=manage]');
  await page.locator('[data-detail]').first().waitFor();
  await snapshot(page, 'manage');
  await page.locator('[data-detail]').first().click();
  await page.locator('dialog .post').waitFor();
  await page.click('#close-modal');
  checks.push('管理员查看完整动态');
  await page.click('[data-view=users]');
  await page.locator('tbody tr').nth(3).waitFor();
  assert.equal(await page.locator('tbody tr').count(), 4);
  await snapshot(page, 'users');
  checks.push('用户管理列表');
  await page.click('[data-view=words]');
  await page.fill('#word-form input', '浏览器测试词');
  await page.click('#word-form button');
  const word = page.locator('[data-word="浏览器测试词"]');
  await word.click();
  await page.click('#confirm');
  await word.waitFor({state: 'detached'});
  checks.push('后台词库增删');
}

(async () => {
  const browser = await launchBrowser();
  try {
    await players(browser);
    await administration(browser);
    const mobile = await session(browser, 'alice', 390, 844);
    await snapshot(mobile, 'mobile-web');
    assert(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    checks.push('移动浏览器无横向溢出');
    assert.deepEqual(errors, []);
    checks.push('浏览器无未捕获脚本错误');
    if (out) fs.writeFileSync(path.join(out, 'browser-results.json'), JSON.stringify({passed: checks.length, checks, errors}, null, 2));
    console.log('PASS community UI', checks.length);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
