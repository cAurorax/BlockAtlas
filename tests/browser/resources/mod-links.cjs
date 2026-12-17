const assert = require('node:assert/strict');
const {launchBrowser}=require('../runtime.cjs');
const url=process.env.SOCIAL_TEST_URL;

(async()=>{
  const browser=await launchBrowser();
  try{
    const p=await browser.newPage({viewport:{width:1366,height:840}});
    p.setDefaultTimeout(9000);
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    const ask=async text=>{
      await p.fill('#adjust textarea',text);
      const response=p.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
      await p.press('#adjust textarea','Enter');
      assert((await response).ok());
      await p.waitForSelector('#orb-chat[aria-busy=false]');
      assert.equal(await p.innerText('#bc-error'),'');
    };
    await p.goto(url);
    await p.fill('#username','bob');await p.fill('#password','Bob12345!');
    await p.click('#login-form button');
    await p.click('#orb-open');
    await p.waitForSelector('#adjust button[type=submit]:enabled');
    await ask('帮我找找暮色森林mod');
    const first=p.locator('.orb-mod-link').first();
    const target='#mod/the-twilight-forest-unofficial';
    assert.equal(await p.locator('.orb-mod-link').count(),1);
    assert.equal(await first.getAttribute('href'),target);
    assert.equal(await first.innerText(),'The Twilight Forest Unofficial');
    assert.equal(await p.locator('.bc-answer a[href^="javascript:"]').count(),0);
    await first.click();
    await p.waitForSelector('.mp-hero h1');
    assert.equal(new URL(p.url()).hash,target);
    assert.equal(await p.innerText('.mp-hero h1'),'The Twilight Forest Unofficial');
    assert(await p.isHidden('#assistant-window'));
    await p.click('#orb-open');
    await ask('帮我推荐一个配方查询 Mod');
    const link=p.locator('.bc-answer li .orb-mod-link');
    assert.equal(await link.getAttribute('href'),'#mod/jei');
    await link.click();
    await p.waitForURL('**/#mod/jei');
    await p.locator('.mp-hero h1').filter({hasText:'Just Enough Items'}).waitFor();
    await p.reload();
    await p.click('#orb-open');
    await p.setViewportSize({width:390,height:844});
    assert.equal(await first.getAttribute('href'),target);
    assert.equal(await link.getAttribute('href'),'#mod/jei');
    assert(await p.locator('.orb-mod-results').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    const pack=await (await p.request.get(url+'/api/pack')).json();
    assert.deepEqual(pack.mods,['sodium']);
    assert.equal(pack.messages.at(-1)[4].sources[0].slug,'jei');
    assert.deepEqual(errors,[]);
    console.log('PASS name search, ranked recommendations, in-app navigation, history and preview-only project');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
