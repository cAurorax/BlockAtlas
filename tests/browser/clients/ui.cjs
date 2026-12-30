// Run only on the disposable instance started by tests.integration.clients.verify_ui.
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs/promises');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Run with python -m tests.integration.clients.verify_ui');
const evidence = process.env.ATLAS_UI_EVIDENCE;
const capture = async (page, name) => {
  if (evidence) await page.screenshot({path: path.join(evidence, name + '.png'), animations: 'disabled'});
};

async function friendNavigation(p) {
  const tabs = p.locator('.friends-sections [data-section]');
  const positions = async section => {
    await p.locator(`.friends-sections [data-section="${section}"][aria-current="page"]`).waitFor();
    await p.locator(section === 'friends' ? '#friend-filter' : '#filter-toggle').waitFor();
    const action = p.locator(section === 'friends' ? '#new-room' : '#create-post');
    await action.waitFor();
    const title = await p.locator('#content .page-head h1').boundingBox();
    const contacts = await tabs.nth(0).boundingBox();
    const feed = await tabs.nth(1).boundingBox();
    const primary = await action.boundingBox();
    return {titleX:title.x, titleY:title.y, contactsX:contacts.x, contactsY:contacts.y,
      feedX:feed.x, feedY:feed.y, actionX:primary.x, actionY:primary.y,
      actionRight:primary.x + primary.width};
  };
  await p.click('#rail-nav [data-view=friends]');
  for (const width of [1920, 390]) {
    await p.setViewportSize({width, height:860});
    const initial = await positions('friends');
    const buttons = await tabs.elementHandles();
    for (const section of ['friendsFeed', 'friends']) {
      await p.click(`.friends-sections [data-section="${section}"]`);
      const current = await positions(section);
      assert(await tabs.evaluateAll((now, before) =>
        now.length === 2 && now.every((el, i) => el === before[i]), buttons), 'friend tabs were replaced');
      for (const [key, value] of Object.entries(initial)) {
        assert(Math.abs(current[key] - value) <= 1, `${section} at ${width}: ${key} moved from ${value} to ${current[key]}`);
      }
    }
  }
}

async function navigation(p) {
  await p.click('#create-post');
  await p.fill('#post-content','标签长度测试');
  for (const tag of '甲乙丙丁戊') {
    await p.fill('#post-tags',tag);
    await p.press('#post-tags','Enter');
  }
  await p.fill('#post-tags','己');
  await p.click('#save-post');
  await p.locator('#modal .modal-toast').filter({hasText:'最多 5 个'}).waitFor();
  await capture(p,'ui-post-tags');
  await p.keyboard.press('Escape');
  await p.click('[data-view="worlds"]');
  await p.waitForSelector('.wa-stats');
  await p.evaluate(() => document.fonts.ready);
  for (const width of [320, 375, 390, 768, 900, 901, 960, 1024, 1141, 1280, 1321, 1440, 1501, 1536, 1920, 1366]) {
    await p.setViewportSize({width, height: 860});
    const avatar = await p.locator('#account-home').boundingBox();
    assert(avatar.x >= 0 && avatar.x + avatar.width <= width, 'account menu at ' + width);
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'page overflow at ' + width);
    if (width === 390 || width === 1366) {
      await p.click('#account-home');
      await p.waitForSelector('#logout');
      await p.keyboard.press('Escape');
    }
    if (width === 320 || width === 390) {
      await p.click('#notif-bell');
      const box = await p.locator('#notif-panel').boundingBox();
      assert(box.x >= 0 && box.x + box.width <= width, 'notification panel at ' + width);
      if (width === 390) await capture(p, 'ui-notifications');
      await p.click('#notif-bell');
    }
  }
  await capture(p, 'ui-nav');
  await p.setViewportSize({width:844, height:390});
  await p.click('#rail-toggle');
  const nav = await p.locator('#rail-nav').boundingBox();
  assert(nav.y + nav.height <= 390);
  await p.locator('#rail-nav [data-view=worlds]').scrollIntoViewIfNeeded();
  assert.match(await p.locator('#rail-nav .mc-bench').getAttribute('src'),/crafting_table_front\.png/);
  assert.match(await p.locator('#rail-nav .mc-worlds').evaluate(el=>getComputedStyle(el,'::after').backgroundImage),/filled_map_markings\.png/);
  await capture(p,'ui-landscape');
  await p.keyboard.press('Escape');
  await p.setViewportSize({width:1366, height:860});
  await friendNavigation(p);
  await p.setViewportSize({width:1366, height:860});
}

async function launchSettings(p) {
  await p.click('[data-view=launch]');
  assert.equal(await p.locator('#lv-save').count(),0);
  const updates = [];
  p.on('request', r => {
    if (r.url().endsWith('/launch/settings') && r.method() === 'PUT') updates.push(r.postDataJSON());
  });
  const saved = check => p.waitForResponse(r => r.url().endsWith('/launch/settings') && r.ok() &&
    r.request().method()==='PUT' && check(r.request().postDataJSON()));
  await p.click('[data-memory-mode=auto]');
  assert.equal(await p.locator('#lv-memory-body button,#lv-memory-range').count(),0);
  const suggested = parseInt(await p.innerText('#lv-ram-mb'),10);
  assert.equal(await p.locator('#lv-autosave,#lv-advanced,#lv-jump-log').count(),0);
  assert.match(await p.locator('#lv-memory-body .horse-bar').evaluate(el=>getComputedStyle(el).backgroundImage),/jump_bar_background\.png/);
  await p.click('[data-adv-tab=jvm]');
  await p.fill('#lv-jvm-input','-Dkeep=123');
  const stage = await p.waitForSelector('#lv-beacon-stage',{state:'attached'});
  await p.click('[data-memory-mode=manual]');
  assert.equal(await p.inputValue('#lv-memory-number'),String(suggested));
  await p.press('#lv-memory-range','Home');
  await p.click('[data-memory-adopt]');
  assert.equal(await p.inputValue('#lv-memory-number'),String(suggested));
  await p.click('[data-memory-mode=auto]');
  assert.equal(await p.locator('#lv-memory-body button,#lv-memory-range').count(),0);
  assert(await stage.evaluate(el=>el.isConnected));
  assert.equal(await p.inputValue('#lv-jvm-input'),'-Dkeep=123');
  await p.fill('#lv-jvm-input','');
  await p.click('[data-memory-mode=manual]');
  const field = p.locator('#lv-memory-number');
  const mb = Math.min(4096, Number(await field.getAttribute('max')));
  await field.selectText();
  await field.pressSequentially(String(mb));
  const charge=await p.locator('#lv-memory-body .horse-bar i').evaluate(el=>getComputedStyle(el).getPropertyValue('--charge'));
  const min=Number(await field.getAttribute('min')),max=Number(await field.getAttribute('max'));
  assert.ok(Math.abs(parseFloat(charge)-100*(mb-min)/(max-min))<0.01);
  assert.equal(await field.inputValue(), String(mb));
  await Promise.all([saved(s => s.width===1600), p.click('[data-size-preset="1600x900"]')]);
  assert.equal(updates.at(-1).memory_mb, mb);
  assert.equal(updates.at(-1).width, 1600);
  await p.reload();
  assert.equal(await field.inputValue(), String(mb));
  await field.scrollIntoViewIfNeeded();
  await capture(p, 'ui-memory');
  const validCount=updates.length;
  for (const [selector, value, expected] of [
    ['#lv-username','bad name','游戏内 ID'],
    ['#lv-memory-number','5','内存 MB'], ['#lv-width','0','窗口宽度'], ['#lv-height','','窗口高度']
  ]) {
    const old = await p.inputValue(selector);
    await p.fill(selector,value);
    await p.locator(selector+'-error').filter({hasText:expected}).waitFor();
    assert.equal(await p.getAttribute(selector,'aria-invalid'),'true');
    assert.equal(updates.length, validCount);
    if (selector === '#lv-width') await capture(p, 'ui-window');
    await p.fill(selector,old);
  }
  // Changes made while an earlier PUT is outstanding must outlive its reply.
  let release;
  const gate=new Promise(res=>{release=res;});
  const endpoint='**/api/launch/settings';
  await p.route(endpoint,async route=>{await gate;await route.continue()},{times:1});
  const first=p.waitForRequest(r=>r.url().endsWith('/launch/settings')&&r.method()==='PUT');
  await p.fill('#lv-width','1234');
  await first;
  const last=saved(s=>s.width===1340);
  await p.fill('#lv-width','1340');
  release();
  await last;
  assert.equal(updates.at(-1).width,1340);
  assert.equal(await p.inputValue('#lv-width'),'1340');
  await p.click('[data-adv-tab=jvm]');
  await p.fill('#lv-jvm-input','-Dblockatlas=123');
  await Promise.all([saved(s=>s.jvm_args==='-Dblockatlas=123'),p.press('#lv-jvm-input','Enter')]);
  assert.equal(updates.at(-1).jvm_args,'-Dblockatlas=123');
  const addArgs = tokens => p.evaluate(args=>document.querySelector('#content').applyAssistantJvm(args),tokens);
  await p.fill('#lv-username','NewDraft');
  assert.equal(await addArgs(['-XX:+UseG1GC','-XX:+UseG1GC','-XX:MaxGCPauseMillis=100']),2);
  assert.equal(updates.at(-1).username,'NewDraft');
  assert.equal(updates.at(-1).jvm_args,'-Dblockatlas=123 -XX:+UseG1GC -XX:MaxGCPauseMillis=100');
  assert.equal(await addArgs(['-XX:+UseG1GC']),0);
  await assert.rejects(addArgs(['-XX:+UseZGC']),/冲突/);
  await assert.rejects(addArgs(['-javaagent:test.jar']),/支持的 JVM/);
  assert.equal(await p.locator('.launch-jvm-chip').count(),3);
  await p.click('[data-jvm-remove="2"]');
  await p.click('[data-jvm-remove="1"]');
  await p.click('[data-jvm-remove]');
  await p.fill('#lv-username','AutoSave');
  // Leave before the debounce expires.
  await p.click('#rail-nav [data-view=feed]');
  await p.click('#rail-nav [data-view=launch]');
  await p.waitForSelector('#lv-username');
  assert.equal(await p.inputValue('#lv-username'),'AutoSave');
  assert.equal(await p.inputValue('#lv-width'),'1340');
  assert.equal(updates.at(-1).jvm_args,'');
  await p.fill('#lv-width','1450');
  await p.reload();
  await p.waitForSelector('#lv-width');
  assert.equal(await p.inputValue('#lv-width'),'1450');
}

async function lobby(p) {
  let running = false;
  const actions = [];
  await p.route('**/api/coop/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path !== '/api/coop/status') {
      actions.push(path);
      running = path === '/api/coop/radmin/start';
    }
    await route.fulfill({json:{
      radmin:{supported:true,installed:true,state:running?'running':'stopped',address:running?'26.1.2.3':'',can_open:true},
      lan_addresses:['192.168.1.20']
    }});
  });
  await p.click('[data-view=coop]');
  await p.waitForSelector('[data-vpn-start]:visible');
  assert.equal(await p.locator('[data-start],[data-stop],[data-join],.coop-log,[data-memory]').count(),0);
  assert(await p.isDisabled('[data-send]') && await p.isDisabled('[data-copy]'));
  await p.click('[data-vpn-start]');
  await p.waitForSelector('[data-vpn-stop]:visible');
  assert.equal(await p.inputValue('[data-address]'),'26.1.2.3');
  assert.equal(await p.inputValue('[data-port]'),'');
  await p.fill('[data-port]','27778');
  assert.equal(await p.innerText('[data-invite-address]'),'26.1.2.3:27778');
  assert(await p.isEnabled('[data-send]'));
  await p.fill('[data-address]','127.0.0.1');
  assert(await p.isDisabled('[data-send]'));
  await p.fill('[data-address]','26.1.2.3');
  await p.click('[data-vpn-stop]');
  await p.click('[data-cancel-stop]');
  assert.equal(actions.length,1);
  await p.click('[data-vpn-stop]');
  await p.click('[data-confirm-stop]');
  await p.waitForSelector('[data-vpn-start]:visible');
  assert(await p.isDisabled('[data-copy]'));
  await p.selectOption('select[data-mode]', 'lan');
  assert.equal(await p.innerText('[data-invite-address]'),'192.168.1.20:27778');
  const address = await p.waitForSelector('[data-address]');
  await p.click('[data-role=member]');
  assert.match(await p.innerText('.join-card'),/直接连接/);
  await p.click('[data-refresh]');
  await p.getByText('联机状态已刷新').waitFor();
  assert(await address.evaluate(el=>el.isConnected));
  await p.click('[data-role=host]');
  assert.equal(await p.inputValue('select[data-mode]'),'lan');
  assert.equal(await p.inputValue('[data-port]'),'27778');
  await capture(p,'ui-lobby');
  assert.deepEqual(actions,['/api/coop/radmin/start','/api/coop/radmin/stop']);
  await p.unroute('**/api/coop/**');
}

async function pickup(p, browser) {
  const bundle = await (await p.request.post(url + '/api/pack/export')).json();
  const expected = await (await p.request.get(url + bundle.url)).body();
  await p.click('#rail-nav [data-view=bench]');
  await p.waitForSelector('#pack-pickup + #share-pack');
  const benchUrl = p.url();
  const search = await p.waitForSelector('#pack-search');
  await search.fill('Sodium');
  const dialog = p.locator('#pack-pickup-form');
  const code = dialog.locator('input');
  await p.click('#pack-pickup');
  await dialog.waitFor();
  assert(await code.evaluate(el => el === document.activeElement));
  await code.fill('ExpiredDemoCode');
  await code.press('Enter');
  await dialog.getByRole('alert').filter({hasText:'已过期'}).waitFor();
  for (const value of [bundle.code, url + bundle.url + '?source=friend']) {
    await code.fill(value);
    const [file] = await Promise.all([p.waitForEvent('download'), dialog.getByText('下载 .mrpack').click()]);
    assert.equal(file.suggestedFilename(), 'BlockAtlas.mrpack');
    const bytes = await fs.readFile(await file.path());
    assert.equal(bytes.readUInt32LE(14), expected.readUInt32LE(14));
    assert.equal(await code.inputValue(), bundle.code);
    await dialog.getByRole('status').filter({hasText:'已开始下载'}).waitFor();
  }
  const draft = await (await p.request.get(url + '/api/pack')).json();
  const before = await p.locator('[data-preset-load]').count();
  for (const repeated of [false, true]) {
    if (repeated) await p.click('#pack-pickup');
    await code.fill(repeated ? bundle.code : url + bundle.url + '?source=friend');
    const [response] = await Promise.all([
      p.waitForResponse(r => r.url() === url + '/api/pack/pickup'),
      repeated ? code.press('Enter') : dialog.getByText('添加到方案').click(),
    ]);
    const saved = await response.json();
    assert.equal(saved.already_saved, repeated);
    await dialog.waitFor({state:'hidden'});
    await p.locator('[data-preset-load="' + saved.id + '"]').waitFor();
    assert.equal(await p.locator('[data-preset-load]').count(), before + 1);
    assert.deepEqual(await (await p.request.get(url + '/api/pack')).json(), draft);
  }
  assert.equal(p.url(), benchUrl);
  assert.equal(await search.inputValue(), 'Sodium');
  await search.fill('');
  await p.click('#pack-pickup');
  assert.equal(await code.inputValue(), '');
  await p.click('#close-modal');
  await p.click('#rail-nav [data-view=feed]');
  await p.waitForSelector('.journal');

  const q = await browser.newPage({viewport:{width:390,height:844}});
  try {
    await q.goto(url + '/pickup');
    await q.fill('[name=code]','/?wrong');
    await q.click('form button');
    await q.waitForSelector('#code[aria-invalid=true]');
    await q.fill('[name=code]','ExpiredDemoCode');
    await q.click('form button');
    await q.locator('[role=alert]').filter({hasText:'已过期'}).waitFor();
    assert.equal(q.url(),url + '/pickup');
    await capture(q,'ui-pickup');
    await q.fill('[name=code]',' ' + bundle.code + ' ');
    const [dl] = await Promise.all([q.waitForEvent('download'),q.click('form button')]);
    assert.equal(dl.suggestedFilename(),'BlockAtlas.mrpack');
    // Each download gets a fresh ZIP timestamp. Compare the one-file manifest's
    // CRC and uncompressed size instead of comparing the timestamp bytes.
    const received = await fs.readFile(await dl.path());
    assert.equal(received.readUInt32LE(0), 0x04034b50);
    assert.equal(received.readUInt32LE(14), expected.readUInt32LE(14));
    assert.equal(received.readUInt32LE(22), expected.readUInt32LE(22));
    await q.waitForSelector('#bag[src$="bundle_filled.png"]');
    await q.fill('#code',url+bundle.url+'?source=test');
    await q.waitForSelector('#bag[src$="/bundle.png"]');
    const [linkFile]=await Promise.all([q.waitForEvent('download'),q.click('form button')]);
    assert.equal(await q.inputValue('#code'),bundle.code);
    assert.equal((await fs.readFile(await linkFile.path())).readUInt32LE(14),expected.readUInt32LE(14));
  } finally { await q.close(); }
}

async function admin(p, browser) {
  assert((await p.request.post(url + '/api/posts/1/report', {data:{reason:'演示工单'}})).ok());
  const admin = await browser.newPage({viewport:{width:1280,height:860}});
  admin.setDefaultTimeout(10000);
  await admin.goto(url+'/admin');
  await admin.click('[data-demo=admin]');
  await admin.click('#login button.primary');
  await admin.click('[data-view=settings]');
  await admin.waitForSelector('#admin-models [data-ai-form=text]');
  assert.equal(await admin.locator('#assistant-root,#orb-open').count(),0);
  await admin.click('[data-view=users]');
  const search = await admin.waitForSelector('#filter input');
  await search.fill('_');
  await admin.click('#filter button');
  await admin.getByText(/共 1 页.*0 条/).waitFor();
  assert(await search.evaluate(el=>el.isConnected));
  await admin.click('[data-view=reports]');
  await admin.click('[data-case]');
  await admin.selectOption('#decision select','hide');
  await admin.fill('#decision textarea','隔离测试中的核查说明');
  assert.equal(await admin.locator('[data-view=ai],#summary,#recap,.case-summary').count(),0);
  assert.equal(await admin.locator('#assistant-root,#orb-open,#assistant-window').count(),0);
  assert.doesNotMatch(await admin.innerText('#modal'), /整理证据|在线模型|本地整理/);
  const evidence = await admin.locator('#modal .evidence').allTextContents();
  assert.equal(evidence[0],'演示工单');
  await admin.click('#origin');
  await admin.waitForSelector('#modal .post');
  assert.equal(await admin.locator('#summary,#orb-open').count(),0);
  await admin.click('#backcase');
  assert.ok(!await admin.isVisible('#admin-models'));
  assert.equal(await admin.inputValue('#decision select'),'hide');
  assert.equal(await admin.inputValue('#decision textarea'),'隔离测试中的核查说明');
  assert.deepEqual(await admin.locator('#modal .evidence').allTextContents(),evidence);
  await capture(admin, 'ui-admin-review');
  await admin.selectOption('#decision select','keep');
  await admin.click('#decision button');
  await admin.waitForSelector('#modal',{state:'hidden'});
  for(let i=0; i<16; i++) {
    const data = {content:'管理端分页测试 ' + i, visibility:'public'};
    assert((await p.request.post(url+'/api/posts',{data})).ok());
  }
  await admin.click('[data-view=manage]');
  await admin.fill('#filter input','管理端分页测试');
  const filtered = admin.waitForResponse(r=>r.url().includes('/api/posts?') && new URL(r.url()).searchParams.get('q')==='管理端分页测试');
  await admin.click('#filter button');
  await filtered;
  await admin.getByText(/16 条/).waitFor();
  await admin.setViewportSize({width:375,height:780});
  await admin.waitForSelector('.cell-label');
  const box=await admin.locator('[data-delpost]').first().boundingBox();
  assert(box.x>=0 && box.x+box.width<=375);
  await admin.locator('[data-detail]').first().click();
  await admin.waitForSelector('#modal .post');
  await admin.keyboard.press('Escape');
  await admin.setViewportSize({width:1280,height:860});
  await admin.fill('#filter input','待提交的查询');
  await admin.click('[data-page="1"]');
  await admin.getByText(/第 2 页/).waitFor();
  assert.equal(await admin.inputValue('#filter input'),'待提交的查询');
  await admin.click('[data-delpost]');
  await admin.click('#confirm');
  await admin.getByText(/第 1 页 \/ 共 1 页.*15 条/).waitFor();
  assert.equal(await admin.locator('[data-delpost]').count(),15);
  await admin.locator('.pager').scrollIntoViewIfNeeded();
  await capture(admin,'ui-admin-pages');
  await admin.close();
}

(async () => {
  const browser = await launchBrowser();
  try {
    const p = await browser.newPage({viewport:{width:1366,height:860},reducedMotion:'reduce',locale:'zh-CN'});
    const errors = [];
    p.on('pageerror',e => errors.push(e.message));
    p.setDefaultTimeout(10000);
    await p.goto(url);
    await p.fill('#username','alice');
    await p.fill('#password','Alice123!');
    await p.click('#login-form button');
    await p.waitForSelector('.journal');
    await navigation(p);
    await launchSettings(p);
    await lobby(p);
    await require('./worlds.cjs')(p, url, capture);
    await pickup(p, browser);
    await admin(p, browser);
    await require('../resources/library-draft.cjs')(p, capture);
    await require('../packs/conflicts.cjs')(p, capture);
    await require('../community/sharing.cjs')(p, capture);
    assert.deepEqual(errors,[]);
    console.log('PASS navigation, launch validation, lobby, retained snapshots, gallery privacy, pickup and admin.');
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode=1;});
