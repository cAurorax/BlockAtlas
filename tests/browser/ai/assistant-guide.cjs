const assert=require('node:assert/strict');
const {launchBrowser}=require('../runtime.cjs');

(async()=>{
  const browser=await launchBrowser();
  try{
    const p=await browser.newPage({viewport:{width:1366,height:840},locale:'zh-CN'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/api/pack/threads/summary',r=>r.fulfill({json:{}}));
    await p.goto(process.env.SOCIAL_TEST_URL);
    await p.fill('#username','bob');
    await p.fill('#password','Bob12345!');
    await p.click('#login-form button');
    await p.click('#orb-open');
    await p.waitForSelector('#adjust button[type=submit]:enabled');
    await p.click('#orb-network');
    await p.click('#orb-tools');
    assert.equal(await p.locator('[data-guide],#orb-guide').count(),0);
    await p.click('#orb-tools');
    for(const [question,expected] of [
      ['我想在方块工坊备份自己的世界存档，该点哪里？',/快照/],
      ['在这个网站上怎么查看最近30天的 AI 用量？',/30|三十/],
    ]){
      await p.fill('#adjust textarea',question);
      const req=p.waitForRequest(r=>r.url().endsWith('/api/pack/chat-stream'));
      await p.press('#adjust textarea','Enter');
      const ctx=(await req).postDataJSON().context;
      assert.equal(ctx.online,false);
      assert.ok(!ctx.wiki&&!ctx.guide);
      await p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached',timeout:150000});
      assert.equal(await p.locator('#bc-error').innerText(),'');
      const reply=p.locator('.bc-answer').last();
      const answer=await reply.locator('.bc-text').innerText();
      console.log(answer.slice(0,230));
      assert.match(answer,expected);
      assert.doesNotMatch(answer,/不在网页|只能在本机启动器|search_workshop_guide/);
      assert.ok(await reply.locator('[data-tool=search_workshop_guide]').count());
      assert.equal(await reply.locator('.orb-sources').count(),0);
    }
    const pack=await (await p.request.get(process.env.SOCIAL_TEST_URL+'/api/pack')).json();
    for(const [, , ,steps,meta] of pack.messages.slice(-2)){
      assert.equal(meta.guide_sources,undefined);
      assert.ok(steps.some(s=>s.tool==='search_workshop_guide'&&!s.items.length));
    }
    assert.deepEqual(errors,[]);
    console.log('PASS automatic guide with network search disabled, no manual guide or source documents');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
