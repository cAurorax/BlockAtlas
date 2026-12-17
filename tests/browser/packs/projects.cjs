const assert = require('node:assert/strict');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
const evidence = process.env.ATLAS_UI_EVIDENCE;

(async()=>{
  const browser=await launchBrowser();
  const page=await browser.newPage({viewport:{width:1366,height:860},locale:'zh-CN'});
  page.setDefaultTimeout(6500);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const capture=async name=>{if(evidence) await page.screenshot({path:path.join(evidence,'project-'+name+'.png'),animations:'disabled'})};
  const click=selector=>page.click(selector);
  const get=async suffix=>(await page.request.get(url+'/api/'+suffix)).json();
  const tool=op=>click('#pack-projects-bar [data-project-action="'+op+'"]');
  const wait=sel=>page.waitForSelector(sel);
  const submit=()=>click('#modal .pp-form button[type=submit]');
  const version = '.pp-status input[name=version_name]';
  const status=t=>page.waitForFunction(text=>{
    const input=document.querySelector('.pp-status input');
    return input && !input.readOnly && (input.value || input.placeholder) === text
      || document.querySelector('.pp-status [role=status]')?.textContent.includes(text);
  },t);
  const commit=async(message,rev)=>{
    await status('未提交');
    await tool('commit');
    await page.fill('#modal [name=message]',message);
    await submit();
    await status('v'+rev);
    await status('已提交');
  };
  const tag=s=>'[data-pack-tag="'+s+'"]';
  const idle=()=>wait('.radar-tags:not([aria-busy])');
  try{
    await page.goto(url);
    await click('.demo-options summary');
    await click('[data-demo=alice]');
    await click('#login-form button');
    await click('#rail-nav [data-view=bench]');
    await wait('.pack-radar-chart');
    // The project bar and radar load independently. Hold the latter until
    // the version editor is already interactive, as on a busier machine.
    let releaseRadar;
    const holdRadar = new Promise(resolve => { releaseRadar = resolve; });
    await page.route('**/api/pack/radar', async route => {
      await holdRadar;
      await route.continue();
    }, {times: 1});
    const radarReload = page.waitForResponse('**/api/pack/radar');
    await tool('create');
    await page.fill('.pp-form [name=name]','山林探险');
    await submit();
    await status('v1');
    const chart = await page.locator('.pack-radar-chart').elementHandle();
    const tagInput = await page.locator('.radar-add input').elementHandle();
    await tagInput.fill('待续');
    releaseRadar();
    await (await radarReload).finished();
    await wait('#pack-radar-slot:not([aria-busy]) .pack-radar-chart');
    assert.ok(await tagInput.evaluate(el => el.isConnected && el === document.activeElement && el.value === '待续'),
      'a delayed radar response must keep the custom tag input, focus and pending text');
    await tagInput.fill('');
    await page.fill(version, '不保存');
    await page.press(version,'Escape');
    await status('v1');
    await page.fill(version, '首版 1.0');
    await page.press(version, 'Enter');
    await status('首版 1.0');
    assert.equal((await get('pack/projects')).commits[0].version_name, '首版 1.0');
    assert.ok(!await page.isVisible('#modal[open]'), 'editing the version must not open a dialog');
    assert.ok(await chart.evaluate(el=>el.isConnected), 'an unchanged radar must survive project creation and inline rename');
    await page.fill(version,'');
    await page.locator(version).blur();
    await status('v1');
    assert.equal((await get('pack/projects')).commits[0].version_name, '');
    await page.fill(version,'首版 1.0');
    await page.locator(version).blur();
    await status('首版 1.0');
    await capture('inline-name');
    await wait('.pack-origin:has-text("山林探险")');
    await page.route('**/api/pack/tags',async route=>{
      await new Promise(resolve=>setTimeout(resolve,210));
      await route.continue();
    });
    await page.evaluate(()=>{
      const nodes=[...document.querySelectorAll('.radar-choices button,.pack-radar-chart,.radar-add input')];
      const before=nodes.map(n=>n.getBoundingClientRect().left);
      const changes=[];
      const observer=new MutationObserver(records=>{
        if(records.some(r=>r.attributeName==='disabled'))changes.push('disabled');
      });
      observer.observe(document.querySelector('.radar-tags'),{subtree:true,attributes:true});
      window.unchangedChips=()=>{
        observer.disconnect();
        return [...changes,...nodes.filter((n,i)=>!n.isConnected||Math.abs(n.getBoundingClientRect().left-before[i])>1)
          .map(n=>n.innerText||n.tagName)];
      };
    });
    await click(tag('冒险'));
    await click(tag('优化'));
    await click(tag('优化'));
    await page.fill('.radar-add input','山地生存');
    await page.press('.radar-add input','Enter');
    await click(tag('山地生存'));
    await idle();
    assert.deepEqual(await page.evaluate(()=>window.unchangedChips()),[]);
    await page.unroute('**/api/pack/tags');
    assert.deepEqual((await get('pack')).pack_tags,['冒险']);
    await commit('确定冒险主题',2);
    const first=(await get('pack/projects')).commits.at(-1).id;
    await tool('tree');
    await click('[data-commit-id="'+first+'"]');
    await click('.pp-history [data-project-action=branch]');
    await page.fill('.pp-form [name=name]','轻量路线');
    await submit();
    await wait('[data-branch-switch][title="轻量路线"]');
    await status('首版 1.0');
    await wait(tag('冒险')+'[aria-pressed=false]');
    await click(tag('优化'));
    await idle();
    await commit('加入优化标签',3);
    await page.selectOption('[data-branch-switch]',{label:'主分支'});
    await wait('[data-branch-switch][title="主分支"]');
    await status('v2');
    await tool('merge');
    await wait('.pp-preview .pp-diff');
    await capture('merge');
    await page.fill('.pp-form [name=version_name]','2.0-RC');
    await submit();
    await status('2.0-RC');
    await wait(tag('优化')+'[aria-pressed=true]');
    await wait(tag('冒险')+'[aria-pressed=true]');
    const state=await get('pack/projects');
    assert.equal(state.commits[0].parents.length,2);
    await capture('bench');
    await tool('tree');
    await wait('.pp-changes .pp-diff');
    await capture('tree');
    const old=await page.locator('.pp-graph').elementHandle();
    await click('[data-commit-id="'+first+'"]');
    assert.ok(await old.evaluate(el=>el.isConnected), 'selecting a commit must retain the branch graph');
    await click('.pp-history [data-project-action=publish]');
    await submit();
    await wait('#post-form');
    assert.match(await page.innerText('#post-form .pack-attach'),/首版 1\.0/);
    await page.fill('#post-content','公开基础分支');
    // Even with a slow refresh the next publish must offer updating this post.
    await page.route('**/api/pack/projects',async route=>{
      await new Promise(resolve=>setTimeout(resolve,350));
      await route.continue();
    });
    const published=page.waitForResponse(r=>r.url()===url+'/api/posts'&&r.request().method()==='POST');
    await click('#save-post');
    const post=await (await published).json();
    assert.deepEqual(post.pack.pack_tags,[]);
    assert.equal((await get('pack/projects')).branch.head,state.branch.head);
    await page.waitForSelector('#modal[open]',{state:'hidden'});
    await page.unroute('**/api/pack/projects');
    await tool('publish');
    await submit();
    await page.selectOption('#publication-target',String(post.id));
    await click('#publication-choice button[type=submit]');
    await wait('#post-form');
    await click('#save-post');
    await page.waitForSelector('#modal[open]',{state:'hidden'});
    const update=await get('posts/'+post.id);
    assert.equal(update.pack.revision,2);
    assert.equal(update.pack.version_name,'2.0-RC');
    assert.deepEqual(new Set(update.pack.pack_tags),new Set(['优化','冒险']));
    for(const width of [390,320,768,1366]){
      await page.setViewportSize({width,height:800});
      await page.waitForTimeout(80);
      assert.ok(await page.locator('#pack-projects-bar').evaluate(n=>n.scrollWidth<=n.clientWidth+1),'bar overflows '+width);
      await tool('tree');
      await wait('.pp-changes .pp-diff');
      assert.ok(await page.locator('#modal').evaluate(n=>n.scrollWidth<=n.clientWidth+1),'tree overflows '+width);
      if(width===390)await capture('tree-mobile');
      await page.keyboard.press('Escape');
    }
    assert.deepEqual(errors,[]);
    console.log('PASS: stable rapid tag toggles, create, fork old commit, switch, merge, graph, custom version names across branch and release, mobile layouts');
  }catch(err){
    await capture('error');
    console.error(errors,await page.locator('#modal[open],.toast').allTextContents().then(x=>x.join(' ').slice(-320)));
    throw err;
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
