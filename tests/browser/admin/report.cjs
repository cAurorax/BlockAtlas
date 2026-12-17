// Run against the throwaway database created by tests.integration.admin.verify_report_ui.
const assert = require('node:assert/strict');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Run python -m tests.integration.admin.verify_report_ui');

(async () => {
  const browser = await launchBrowser();
  const errors = [];
  async function open(route, width) {
    const context = await browser.newContext({viewport: {width, height: 900}, reducedMotion: 'reduce'});
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    page.setDefaultTimeout(10000);
    await page.goto(url + route);
    return page;
  }
  try {
    const p = await open('/', 1366);
    await p.fill('#username', 'alice');
    await p.fill('#password', 'Alice123!');
    await p.click('#login-form button');
    await p.waitForSelector('[data-post-id="3"]');
    assert.equal(await p.locator('[data-report="3"]').count(), 0);
    const submit = (id, reason) => p.request.post(url + '/api/posts/' + id + '/report', {data: {reason}});
    assert.equal((await submit(3, '自己的帖子')).status(), 403);
    assert.equal((await submit(1, '    ')).status(), 422);
    assert.equal((await p.request.get(url + '/api/admin/reports')).status(), 403);

    // Cancelling at card level must not create a ticket or open the detail page.
    await p.click('.post-title-row [data-report="1"]');
    assert((await p.textContent('#flag .report-target')).includes('林场日志'));
    assert(await p.isDisabled('#flag button[type=submit]'));
    await p.click('#flag button[type=button]');
    assert(await p.isEnabled('.post-title-row [data-report="1"]'));
    await p.click('[data-post-id="1"] .post-open');
    await p.setViewportSize({width: 390, height: 840});
    await p.click('.story-detail [data-report="1"]');
    assert(await p.locator('#modal').evaluate(d => d.scrollWidth <= d.clientWidth));
    await p.selectOption('#flag select', {label: '垃圾广告'});
    await p.fill('#flag textarea', '例'.repeat(250));
    assert(await p.isDisabled('#flag button[type=submit]'));
    await p.fill('#flag textarea', '请核对视频开头');
    await p.click('#flag button[type=submit]');
    await p.waitForSelector('[data-report="1"]:disabled');
    assert.match(await p.textContent('#toast'), /已提交/);
    assert.equal((await (await submit(1, '重复提交')).json()).duplicate, true);
    await p.reload();
    await p.waitForSelector('.story-detail [data-report="1"]:disabled');
    await p.click('#social-back');
    await p.waitForSelector('.post-title-row [data-report="1"]:disabled');
    assert.equal((await p.textContent('[data-report="1"]')).trim(), '已举报');
    let replyId;
    const other = await browser.newContext();
    try {
      const login = await other.request.post(url + '/api/auth/login', {
        data: {username: 'carol', password: 'Carol123!'},
      });
      assert(login.ok());
      const post = await other.request.get(url + '/api/posts/1');
      assert.equal((await post.json()).my_report_pending, false);
      const add = async (content, parent_id = null) => {
        const response = await other.request.post(url + '/api/posts/1/comments', {data:{content, parent_id}});
        assert.equal(response.status(),201);
        return (await response.json()).id;
      };
      replyId = await add('待核查的楼中楼 <b>样例</b>', await add('保留的顶层评论'));
      await add('保留的后续回复', replyId);
    } finally {
      await other.close();
    }

    const a = await open('/admin', 1366);
    await a.click('[data-demo=admin]');
    await a.click('#login button[type=submit]');
    const pending = a.locator('.stats [data-to=reports]');
    await pending.waitFor();
    assert.equal(await pending.locator('b').innerText(), '1');
    const requests = [];
    a.on('request', request => requests.push(new URL(request.url()).pathname));
    await pending.click();
    await a.waitForSelector('#status');
    assert.equal(await a.inputValue('#status'), 'open');
    await a.getByText('垃圾广告 · 请核对视频开头', {exact: true}).first().waitFor();
    assert.equal(await a.locator('[data-case]:visible').count(), 1);
    await a.click('[data-case]');
    await a.selectOption('#decision select', 'keep');
    await a.fill('#decision textarea', '测试环境审核完毕');
    await a.click('#decision button');
    await a.waitForSelector('#modal', {state: 'hidden'});
    assert(!requests.some(path => path === '/api/admin/workspace' || path.endsWith('/summary')));
    await a.click('[data-view=dashboard]');
    await pending.locator('b').filter({hasText: /^0$/}).waitFor();
    await p.reload();
    await p.waitForSelector('.post-title-row [data-report="1"]:enabled');
    // A reply report must not set the post's own pending flag.
    const flagReply = `[data-report-comment="${replyId}"]`;
    await p.click('[data-post-id="1"] [data-comments]');
    await p.click(flagReply);
    assert.match(await p.innerText('#flag .report-target'), /待核查的楼中楼 <b>样例<\/b>/);
    await p.click('#flag button[type=button]');
    await p.click('[data-post-id="1"] .post-open');
    await p.click(flagReply);
    await p.selectOption('#flag select', {label:'辱骂骚扰'});
    await p.click('#flag [type=submit]');
    await p.waitForSelector(flagReply + ':disabled');
    await p.reload();
    await p.waitForSelector(flagReply + ':disabled');
    assert(await p.isEnabled('[data-report="1"]'));
    const decide = async () => {
      await a.selectOption('#decision select', 'hide');
      await a.fill('#decision textarea', '已核实');
      await a.click('#decision button');
      await a.waitForSelector('#modal', {state:'hidden'});
    };
    await a.click('[data-view=reports]');
    await a.locator('tr').filter({hasText: '评论 #' + replyId}).locator('[data-case]').click();
    assert.equal(await a.innerText('[data-comment-evidence]'), '待核查的楼中楼 <b>样例</b>');
    assert.match(await a.innerText('#decision'), /下架评论并结案/);
    await decide();
    await p.reload();
    await p.getByText('保留的后续回复', {exact:true}).waitFor();
    assert.equal(await p.locator(flagReply).count(),0);
    assert.equal(await p.getByText('保留的顶层评论', {exact:true}).count(),1);
    assert((await submit(1, '再次举报帖子')).ok());

    // Simultaneous tabs in one admin session must agree without losing a typed filter.
    const manage = await a.context().newPage();
    manage.setDefaultTimeout(7000);
    await manage.goto(url + '/admin#manage');
    await manage.click('[data-demo=admin]');
    await manage.click('#login button[type=submit]');
    const row = page => page.locator('tr').filter({has:page.locator('[data-togglepost="1"]')});
    await row(manage).getByText('公开', {exact:true}).waitFor();
    await manage.fill('#filter input','未提交的筛选');
    await a.click('[data-view=reports]');
    await a.locator('tr').filter({hasText:'再次举报帖子'}).locator('[data-case]').click();
    await decide();
    await row(manage).getByText('已下架', {exact:true}).waitFor();
    assert.equal(await manage.inputValue('#filter input'),'未提交的筛选');
    await a.click('[data-view=manage]');
    await row(a).getByText('已下架', {exact:true}).waitFor();
    assert.equal((await p.request.get(url+'/api/posts/1')).status(),404);
    await row(manage).getByText('恢复',{exact:true}).click();
    await manage.click('#confirm');
    await row(a).getByText('公开', {exact:true}).waitFor();
    assert((await p.request.get(url+'/api/posts/1')).ok());
    assert.deepEqual(errors, []);
    console.log('PASS player report, self-report guard, cancel, duplicate, reload, administrator inbox and review.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
