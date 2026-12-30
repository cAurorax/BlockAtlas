// Use the logged-in disposable thread. Only the deliberate transport
// failures are intercepted here. The mixed search goes through the server.
const assert=require('node:assert/strict');
const path=require('node:path');
const stream='**/api/pack/chat-stream';
const ready=p=>p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});

async function retries(p,send){
  const input=p.locator('#adjust textarea');
  const retry=p.locator('#bc-error button');
  const fail=async (value,whileWaiting)=>{
    let release;
    const hold=new Promise(resolve=>{release=resolve});
    await p.route(stream,async route=>{
      await hold;
      await route.fulfill({status:502,json:{detail:'模拟服务暂不可用'}});
    },{times:1});
    await input.fill(value);
    const pending=p.waitForRequest(stream);
    await input.press('Enter');
    const request=(await pending).postDataJSON();
    try{if(whileWaiting)await whileWaiting()}
    finally{release()}
    await ready(p);
    assert.match(await p.innerText('#bc-error'),/模拟服务暂不可用/);
    return request;
  };
  const first=await fail('完整重试');
  const retried=p.waitForRequest(stream);
  await retry.click();
  assert.deepEqual((await retried).postDataJSON(),first);
  await ready(p);
  assert.equal(await p.innerText('#bc-error'),'');

  const changed=await fail('编辑之前');
  await retry.waitFor();
  await input.fill('保留修改后的问题');
  assert.equal(await retry.count(),0);
  assert.equal(await input.inputValue(),'保留修改后的问题');
  assert.notEqual((await send(await input.inputValue())).request_id,changed.request_id);

  const attach=async()=>{
    await p.setInputFiles('#orb-file',path.resolve(__dirname,'../../../frontend/images/mod-preview/jei-recipe-gui.png'));
    await p.click('.orb-crop [data-ok]');
    await p.waitForSelector('#orb-remove');
  };
  await attach();
  const photo=await fail('分析图片',()=>input.fill('这是另一个问题'));
  assert.equal(photo.context.reference.kind,'image');
  assert.equal(await input.inputValue(),'这是另一个问题');
  assert.equal(await retry.count(),0);
  assert.equal(await p.isVisible('#orb-reference'),false);
  assert.equal((await send(await input.inputValue())).context.reference,null);

  await attach();
  const failed=await fail('重试前移除图片');
  await retry.waitFor();
  assert.equal(await p.isVisible('#orb-reference'),true);
  await p.click('#orb-remove');
  assert.equal(await retry.count(),0);
  const current=await send(failed.value);
  assert.notEqual(current.request_id,failed.request_id);
  assert.equal(current.context.reference,null);
  console.log('PASS retry identity, edited questions, in-flight typing, image removal and no stale reference.');
}

async function mixedResources(p,pack,send){
  const before=await pack();
  await send('同时推荐 Mod 和光影包');
  const cards=p.locator('.bc-answer ol li');
  const snapshot=await pack();
  assert.equal(await cards.count(),2);
  assert.deepEqual(new Set(snapshot.recommendations.map(c=>c.kind||'mod')),new Set(['mod','shader']));
  for(const [i,card] of snapshot.recommendations.entries()){
    const line=cards.nth(i);
    const kind=card.kind||'mod';
    assert.match(await line.locator('strong').evaluate(el=>getComputedStyle(el,'::before').content),/counter\(mod-rec\)/);
    const link=await line.locator('.orb-mod-link').getAttribute('href');
    assert.equal(link,kind==='shader'?'https://modrinth.com/shader/dawn-pack':'#mod/'+card.slug);
    const add=line.locator('[data-plan-add]');
    assert.equal(await add.getAttribute('data-kind'),kind);
    assert.ok((await add.getAttribute('aria-label')).includes('第 '+(i+1)+' 项'));
    const request=p.waitForRequest('**/api/pack/action');
    await add.click();
    const body=(await request).postDataJSON();
    assert.equal(body.context.reference.kind,kind);
    assert.equal(body.value,card.slug);
    await ready(p);
    assert.equal(await p.innerText('#bc-error'),'');
    await p.click('[data-discard]');
    await ready(p);
    const after=await pack();
    assert.deepEqual(after.mods,before.mods);
    assert.deepEqual(after.shaders,before.shaders);
  }
  for(const kind of ['mod','shader']){
    const button=p.locator('[data-next-batch="'+kind+'"]');
    assert.match(await button.innerText(),kind==='mod'?/Mod/:/光影包/);
    // Preserve both lists while testing independent, failed next-batch requests.
    await p.route(stream,r=>r.fulfill({status:502,json:{detail:'待重试'}}),{times:1});
    const pending=p.waitForRequest(stream);
    await button.click();
    const body=(await pending).postDataJSON();
    assert.equal(body.context.next_batch,kind);
    await ready(p);
    assert.equal(await p.inputValue('#adjust textarea'),'');
    await p.route(stream,r=>r.fulfill({status:502,json:{detail:'待重试'}}),{times:1});
    const retry=p.waitForRequest(stream);
    await p.click('#bc-error button');
    assert.deepEqual((await retry).postDataJSON(),body);
    await ready(p);
  }
  await p.fill('#adjust textarea','清除重试状态');
  await p.fill('#adjust textarea','');
  console.log('PASS shared ordinals, Mod/shader links, individual preview and per-kind batch retry.');
}

module.exports=async(p,{pack,send})=>{
  await retries(p,send);
  await mixedResources(p,pack,send);
};
