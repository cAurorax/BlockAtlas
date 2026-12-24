const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs/promises');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
const evidence = process.env.ATLAS_UI_EVIDENCE;
const capture = async (page, name) => {
  if(evidence) await page.screenshot({path:path.join(evidence,'dirsync-'+name+'.png'),animations:'disabled'});
};
(async()=>{
  const browser=await launchBrowser();
  const page=await browser.newPage({viewport:{width:1366,height:840},locale:'zh-CN'});
  page.setDefaultTimeout(11000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const login=async (p,player)=>{
    await p.goto(url);
    await p.click('.demo-options summary');
    await p.click('[data-demo='+player+']');
    await p.click('#login-form button');
    await p.waitForSelector('#rail-nav',{state:'attached'});
    if(!await p.isVisible('#rail-nav [data-view=bench]'))await p.click('#rail-toggle');
    await p.click('#rail-nav [data-view=bench]');
    await p.waitForSelector('#sync-pack-shaders');
  };
  const start='#sync-pack-shaders',bar='#pack-install-status [role=progressbar]';
  const task=async p=>(await (await p.request.get(url+'/api/launch/sync')).json()).task;
  try{
    await login(page,'alice');
    assert.equal(await page.innerText(start),'目录同步');
    const groups=page.locator('.pack-component-group');
    await groups.first().locator('summary').click();
    assert.equal(await page.locator('.pack-component-group[open]').count(),1);
    await groups.first().locator('summary').click();
    const scroll=await page.locator('.pack-scroll').evaluateAll(([mods,lights])=>{
      mods.scrollTop=70;
      return [mods.scrollTop,lights.scrollTop,lights.scrollHeight>lights.clientHeight];
    });
    assert.deepEqual(scroll,[70,0,true]);
    await page.route('**/api/pack/shaders', route => route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({token:'cancel-test',added:'Sky',changes:['iris 1.0 → 1.1'],auto_deps:[]}),
    }));
    await page.click(start);
    await page.waitForSelector('#cancel-versions');
    await page.click('#cancel-versions');
    await page.locator('#pack-install-status').filter({hasText:'已取消同步'}).waitFor();
    assert.equal(await page.isDisabled(start),false);
    await page.unroute('**/api/pack/shaders');
    await page.click(start);
    await page.waitForSelector('[data-confirm-sync]');
    assert.match(await page.innerText('.directory-preview'),/上个版本.jar/);
    await page.click('[data-cancel-sync]');
    assert.equal((await task(page)).status,'idle');
    await page.click(start);
    await page.click('[data-confirm-sync]');
    await page.waitForFunction(()=>document.querySelector('#pack-install-status strong')?.textContent.match(/^[1-9]\d?%/));
    assert.equal(await page.isDisabled(start),true);
    assert.match(await page.innerText('#pack-install-status'),/当前文件/);
    await capture(page,'mods');
    const before=(await task(page)).percent;
    await page.reload();
    await page.waitForSelector(bar);
    assert.ok((await task(page)).percent>=before);
    await page.click('#rail-nav [data-view=launch]');
    await page.waitForSelector('#lv-sync-progress [role=progressbar]');
    assert.equal(await page.isDisabled('#lv-toggle'),true);
    await page.click('#rail-nav [data-view=bench]');
    await page.locator('#pack-install-status').filter({hasText:'下载光影包'}).waitFor();
    await capture(page,'shaders');
    await page.locator(bar+'[aria-valuenow="100"]').waitFor();
    const done=await task(page);
    assert.equal(done.status,'success');
    assert.equal(done.removed,3);
    assert.equal(done.skipped,1);
    assert.equal(done.bytes_done,done.bytes_total);
    assert.equal(await fs.readFile(path.join(done.backup,'mods','iris.jar'),'utf8'),'old version');
    assert.equal(await fs.readFile(path.join(done.backup,'shaderpacks','old.zip'),'utf8'),'previous');
    const plans=(await (await page.request.get(url+'/api/launch/sync/plan')).json()).plans;
    assert.ok(plans.mods.in_sync&&plans.shaderpacks.in_sync);
    assert.equal(await fs.readFile(path.join(plans.mods.mods_dir,'options.txt'),'utf8'),'keep');
    await page.click(start);
    await page.locator('#pack-install-status').filter({hasText:'目录已与草稿一致'}).waitFor();
    await page.setViewportSize({width:320,height:640});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=320));
    const bob=await browser.newPage({viewport:{width:375,height:760}});
    await login(bob,'bob');
    await bob.click(start);
    await bob.waitForSelector('[data-confirm-sync]');
    assert.equal(await bob.locator('.directory-preview .launch-warning').count(),2);
    assert.match(await bob.innerText('.directory-preview'),/只保留 Fabric API/);
    await bob.click('[data-confirm-sync]');
    await bob.locator(bar+'[aria-valuenow="100"]').waitFor();
    assert.equal((await task(bob)).removed,22);
    const api = plans.mods.items.find(item=>item.slug==='fabric-api');
    assert.equal(api.status,'synced');
    assert.deepEqual((await fs.readdir(plans.mods.mods_dir)).sort(),[api.filename,'options.txt'].sort());
    assert.ok((await fs.readFile(path.join(plans.mods.mods_dir,api.filename))).includes('fabric.mod.json'));
    assert.deepEqual(await fs.readdir(plans.shaderpacks.shaderpacks_dir),['shader-settings']);
    assert.deepEqual(errors,[]);
    console.log('PASS preview, progress across refresh and navigation, two independent lists, checksum failure, rollback, backups and empty draft.');
  } catch(error){await capture(page,'failure');throw error}
  finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
