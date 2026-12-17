const assert=require('node:assert/strict');
const {launchBrowser}=require('../runtime.cjs');
const url=process.env.SOCIAL_TEST_URL;

async function test(p){
  const errors=[],requests=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{if(r.url().endsWith('/api/pack/chat-stream'))requests.push(r.postDataJSON())});
  await p.route('**/api/pack/threads/summary',route=>route.fulfill({json:{}}));
  await p.goto(url);
  await p.fill('#username','bob');
  await p.fill('#password','Bob12345!');
  await p.click('#login-form button');
  await p.waitForSelector('.portal-hero');
  const open=async()=>{
    await p.click('#orb-open');
    await p.waitForSelector('#adjust button[type=submit]:enabled');
  };
  await open();
  const question='#adjust textarea',chip=p.locator('#orb-wiki');
  const select=async()=>{
    await p.click('#orb-tools');
    await p.click('#orb-context-tools [data-wiki]');
    await chip.waitFor();
  };
  const send=async()=>{
    const response=p.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
    await p.press(question,'Enter');
    assert.ok((await response).ok());
    await p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached',timeout:180000});
    assert.equal(await p.locator('#bc-error').innerText(),'');
    const reply=p.locator('.bc-answer').last();
    const text=await reply.locator('.bc-text').innerText();
    console.log('Answer:',text.slice(0,350));
    console.log('Retrieved:',await reply.locator('.orb-wiki-sources').allInnerTexts());
    assert.ok(await reply.locator('[data-tool=search_vanilla_wiki]').count()>=2);
    assert.equal(await chip.isVisible(),false);
    assert.equal(requests.at(-1).context.online,false);
    return text;
  };
  await p.click('#orb-network');
  const sample='没有煤炭怎么合成火把？说明材料、摆法和一次能做几个。';
  await p.fill(question,sample);
  await select();
  await p.click('#orb-wiki-remove');
  assert.equal(await chip.isVisible(),false);
  await select();
  assert.equal(await p.inputValue(question),sample);
  assert.equal(requests.length,0);
  const recipe=await send();
  assert.equal(requests[0].context.wiki,true);
  assert.match(recipe,/木炭/);
  assert.match(recipe,/木棍/);
  assert.match(recipe,/4|四/);
  assert.doesNotMatch(recipe,/(?:也可以|可以|可|能|随意)互换|互换.{0,4}也(?:行|可)|上下都可以|木棍在上/);
  assert.match(await p.locator('.orb-wiki-sources').innerText(),/配方.*火把/);
  await p.click('.orb-wiki-sources summary');
  assert.match(await p.locator('.orb-wiki-sources details div').innerText(),/第1行.*木炭\s*）?\n第2行.*木棍/);
  await p.fill(question,'我是刚玩原版的新手，怎么打开背包？默认按哪个键？');
  assert.match(await send(),/\bE\b/);
  assert.ok(!requests[1].context.wiki);
  await p.reload();
  await open();
  assert.equal(await p.locator('.orb-wiki-sources').count(),2);
  const href=await p.locator('.orb-wiki-sources a').first().getAttribute('href');
  assert.ok(href.startsWith('https://zh.minecraft.wiki/w/'));
  assert.deepEqual(errors,[]);
  console.log('PASS explicit Wiki, automatic Wiki, network off, history and sources.');
}

(async()=>{
  const browser=await launchBrowser();
  try{
    const page=await browser.newPage({viewport:{width:1366,height:768},locale:'zh-CN'});
    console.log(await page.evaluate(()=>navigator.userAgent));
    await test(page);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
