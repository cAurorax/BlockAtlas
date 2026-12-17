const assert=require('node:assert/strict');
const {launchBrowser}=require('../runtime.cjs');

(async()=>{
  const browser=await launchBrowser();
  try{
    const p=await browser.newPage({viewport:{width:1366,height:840},locale:'zh-CN'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/api/pack/threads/summary',r=>r.fulfill({json:{}}));
    const base=process.env.SOCIAL_TEST_URL;
    const pack=async()=> (await p.request.get(base+'/api/pack')).json();
    await p.goto(base);
    await p.fill('#username','bob');
    await p.fill('#password','Bob12345!');
    await p.click('#login-form button');
    await p.click('#orb-open');
    await p.waitForSelector('#adjust button[type=submit]:enabled');
    async function send(question){
      await p.fill('#adjust textarea',question);
      const sent=p.waitForRequest('**/api/pack/chat-stream');
      await p.press('#adjust textarea','Enter');
      assert.ok((await sent).postDataJSON().context.online);
      await p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached',timeout:200000});
      assert.equal(await p.locator('#bc-error').innerText(),'');
    }
    const start=await pack();
    await send('帮我找两款适合低配电脑的光影包，优先原版风格');
    const state=await pack();
    assert.deepEqual(state.shaders,start.shaders);
    const cards=p.locator('ol[aria-label="最近推荐的光影包"] li');
    console.log('Search',state.search_terms,state.recommendations?.map(x=>x.title));
    assert.equal(await cards.count(),2);
    assert.ok(await p.locator('[data-tool=recommend_shaders]').count()>=4);
    assert.match(await p.locator('.bc-terms').innerText(),/Iris 1\.20\.1/);
    if(process.env.ATLAS_TEST_SHADER_BATCH){
      const seen=new Set(state.recommendations.map(x=>x.project_id));
      const next=p.locator('[data-next-batch="shader"]');
      const sent=p.waitForRequest('**/api/pack/chat-stream');
      await next.click();
      assert.equal((await sent).postDataJSON().context.next_batch,'shader');
      await p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
      const verifyNext=async()=>{
        const result=await pack();
        assert.equal(result.recommendations.length,2);
        assert(result.messages.at(-1)[3].some(step=>step.tool==='next_batch'));
        assert(result.messages.at(-1)[3].some(step=>step.label.includes('上次保留')));
        for(const item of result.recommendations){
          assert(!seen.has(item.project_id));
          seen.add(item.project_id);
        }
      };
      await verifyNext();
      await send('这些光影太吃配置，有更轻量的选择吗？');
      await verifyNext();
    }
    const item=(await pack()).recommendations[0];
    assert.equal(item.kind,'shader');
    assert.notEqual(item.project_id,'beta');
    assert.equal(await cards.first().locator('strong a').getAttribute('href'),'https://modrinth.com/shader/'+item.project_slug);
    const target=await cards.first().locator('strong a').evaluate(link=>{
      link.addEventListener('click',event=>event.preventDefault(),{once:true});
      link.click();
      return link.target;
    });
    assert.equal(target,'_blank');
    const preview=cards.first().locator('[data-plan-add]');
    await preview.click();
    await p.waitForSelector('[data-apply]:enabled',{timeout:90000});
    assert.deepEqual((await pack()).shaders,start.shaders);
    await p.click('[data-discard]');
    await p.waitForSelector('[data-discard]',{state:'detached'});
    await send('把第一款光影加入草稿');
    const plan=(await pack()).messages.at(-1)[4].plan;
    assert.deepEqual(plan?.shaders.added,[item.slug]);
    assert.deepEqual((await pack()).shaders,start.shaders);
    await p.click('[data-apply]');
    await p.waitForSelector('[data-plan-undo]:enabled');
    const applied=await pack();
    assert.ok(applied.mods.includes('iris'));
    assert.equal(applied.shader_pins[item.slug].id,item.version_id);
    assert.ok(await preview.isDisabled());
    await p.click('[data-plan-undo]');
    await p.waitForSelector('[data-plan-undo]',{state:'detached'});
    assert.deepEqual((await pack()).shaders,start.shaders);
    assert.deepEqual((await pack()).mods,start.mods);
    assert.deepEqual(errors,[]);
    console.log('PASS shader search, version checks, preview, choose, Iris, undo');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
