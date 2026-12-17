// Run only against verify_install_ui, which replaces native dialogs and file transfers.
const assert = require('node:assert/strict');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Use python -m tests.integration.launch.verify_install_ui');
const capture = async (p,name) => {
  if (process.env.ATLAS_UI_EVIDENCE)
    await p.screenshot({path:path.join(process.env.ATLAS_UI_EVIDENCE,name+'.png'),animations:'disabled'});
};

async function check(p) {
  const errors = [], opened = [], started = [];
  p.on('pageerror', e => errors.push(e.message));
  p.on('request', r => {
    if (/\/launch\/(folders|logs)/.test(r.url())) opened.push(r.url());
    if (r.method() === 'POST' && r.url().endsWith('/launch/install')) started.push(r.url());
  });
  p.setDefaultTimeout(10000);
  const click = selector => p.click(selector);
  const wait = selector => p.waitForSelector(selector);
  const task = async () => (await (await p.request.get(url+'/api/launch/install')).json()).task;
  const directory = p.locator('#lv-install-directory');
  await p.goto(url);
  await p.fill('#username','alice');
  await p.fill('#password','Alice123!');
  await click('#login-form button');
  await click('#rail-nav [data-view=launch]');
  await wait('#lv-install');
  // No native dialogs or accidental creation of content folders on a fresh setup.
  for (const selector of ['#lv-log-toggle','#lv-export','[data-open-folder=mods]','[data-open-folder=shaderpacks]']) {
    await click(selector);
    await p.locator('#toast').filter({hasText:'请先安装游戏本体'}).waitFor();
  }
  await click('#orb-open');
  await click('#orb-tools');
  await click('#orb-context-tools [data-diagnosis]');
  await p.locator('#bc-error').filter({hasText:'请先安装游戏本体'}).waitFor();
  assert.deepEqual(opened,[]);
  await click('#orb-hide');

  const base = await directory.inputValue();
  await directory.fill('relative/path');
  await click('#lv-apply-dir');
  await p.locator('#toast').filter({hasText:'绝对路径'}).waitFor();
  assert.equal((await task()).status,'idle');
  await directory.fill(path.join(base,'备用目录','.minecraft'));
  await click('#lv-apply-dir');
  await p.waitForFunction(dir => document.querySelector('#lv-install-directory').value === dir,path.join(base,'备用目录'));
  await click('#lv-default-dir');
  await p.waitForFunction(dir => document.querySelector('#lv-install-directory').value === dir,base);
  // Cancelling a stalled shell must re-enable the entire form. Late responses
  // from the aborted request must not apply a path.
  let release, signal;
  const received = new Promise(resolve => { signal = resolve; });
  const pending = new Promise(resolve => { release = resolve; });
  await p.route('**/api/launch/install/pick',async r => {
    signal();
    await pending;
    await r.fulfill({json:{path:path.join(base,'已取消的目录')}}).catch(()=>{});
  },{times:1});
  await click('#lv-install-pick');
  await received;
  await p.locator('#lv-install-pick').filter({hasText:'取消等待'}).click();
  await p.locator('#lv-install-pick').filter({hasText:'选择目录'}).waitFor();
  release();
  assert.equal(await directory.inputValue(),base);
  assert(await directory.isEnabled());
  await click('#lv-install-pick');
  await p.waitForFunction(dir => document.querySelector('#lv-install-directory').value === dir,path.join(base,'测试下载目录'));
  await p.reload();
  await wait('#lv-install');
  assert.equal(await directory.inputValue(),path.join(base,'测试下载目录'));
  await p.evaluate(()=>scrollTo(0,0));
  await capture(p,'install-location');
  await p.setViewportSize({width:320,height:730});
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.setViewportSize({width:1366,height:860});
  const input=await p.waitForSelector('#lv-width');
  await click('#lv-install');
  await wait('#lv-install-pause');
  await p.waitForFunction(()=>parseInt(document.querySelector('#lv-install-percent').textContent)>0);
  await click('#lv-install-pause');
  await wait('#lv-install-resume');
  assert(await input.evaluate(el=>el.isConnected));
  const paused = await task();
  assert.equal(paused.status,'paused');
  assert.equal(await p.innerText('#lv-install-percent'),paused.percent+'%');
  assert.equal(await p.getAttribute('[role=progressbar][aria-label=安装进度]','aria-valuenow'),String(paused.percent));
  await p.reload();
  await wait('#lv-install-resume');
  assert.equal((await task()).percent,paused.percent);
  await capture(p,'install-paused');
  await p.setViewportSize({width:320,height:730});
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await capture(p,'install-mobile');
  await p.setViewportSize({width:1366,height:860});
  await click('#lv-install-resume');
  await wait('#lv-install-pause');
  await click('#rail-nav [data-view=feed]');
  await click('#rail-nav [data-view=launch]');
  await wait('#lv-install-pause');
  await click('#lv-install-cancel');
  await wait('#lv-install');
  assert.equal((await task()).status,'cancelled');
  assert.equal(await p.innerText('#lv-install-stage'),'下载已取消');
  await click('#lv-install');
  await wait('#lv-install-pause');
  await p.reload();
  await wait('#lv-install-pause');
  await wait('#lv-toggle');
  assert.equal((await task()).status,'success');
  assert.match(await p.innerText('#lv-install-title'),/100%/);
  await click('#lv-reinstall');
  await p.locator('#lv-install-stage').filter({hasText:'重装失败'}).waitFor();
  assert.equal(await p.innerText('#lv-install-detail'),'模拟资源下载失败');
  assert.equal(await p.locator('.launch-install-strip.is-ready').count(),0);
  await click('#lv-reinstall');
  await p.locator('#lv-install-title').filter({hasText:'安装完成 100%'}).waitFor();
  assert.equal((await task()).status,'success');
  assert(await p.isHidden('#lv-install-progress'));
  await click('[data-game-path]');
  await directory.waitFor();
  await click('#orb-open');
  await click('#orb-tools');
  await click('#orb-context-tools [data-diagnosis]');
  const chooseLog=p.locator('#orb-log-state button').filter({hasText:'选择日志'});
  await chooseLog.waitFor();
  assert(await p.isVisible('#adjust textarea'));
  // The attachment prompt can stay open during an install directory switch.
  await p.press('#lv-default-dir','Enter');
  await wait('#lv-install');
  await chooseLog.click();
  await p.locator('#bc-error').filter({hasText:'请先安装游戏本体'}).waitFor();
  assert.ok(await p.isEnabled('#orb-tools'));
  assert.equal(opened.length,1);
  assert(opened[0].endsWith('/logs/attachment'));
  await click('#orb-hide');
  await click('#lv-install-pick');
  await wait('#lv-toggle');
  assert.equal(started.length,4);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser = await launchBrowser();
  const p=await browser.newPage({viewport:{width:1366,height:860},locale:'zh-CN',reducedMotion:'reduce'});
  try {
    await check(p);
    console.log('PASS install gate, directory, byte progress, pause/resume, cancellation, navigation and reload.');
  } catch(error) { await capture(p,'install-failure'); throw error; }
  finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
