// Only run in verify_diagnosis_ui's disposable launcher with stub commands.
const assert = require('node:assert/strict');
const path = require('node:path');
const { createHash } = require('node:crypto');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Run via python -m tests.integration.launch.verify_diagnosis_ui');

async function check(p) {
  p.setDefaultTimeout(8000);
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  await p.goto(url);
  await p.fill('#username', 'alice');
  await p.fill('#password', 'Alice123!');
  await p.click('#login-form button');
  await p.click('[data-view=launch]');
  const text = p.locator('#adjust textarea'),log = p.locator('#lv-log-text');
  const ref = p.locator('#orb-reference .orb-log'), send = p.locator('#adjust [type=submit]');
  const requests=[];
  p.on('request', request=>{
    if(request.url().endsWith('/pack/chat-stream'))requests.push(request.postDataJSON());
    if(request.url().endsWith('/logs/analyze'))errors.push('legacy diagnosis endpoint');
  });
  const capture = async name => {
    if (process.env.ATLAS_UI_EVIDENCE) await p.locator('#assistant-window').screenshot({
      path: path.join(process.env.ATLAS_UI_EVIDENCE, name + '.png'), animations:'disabled'
    });
  };
  async function crash() {
    const started = p.waitForResponse(r => r.url().endsWith('/launch/start'));
    if(await p.isVisible('#assistant-window'))await p.click('#orb-hide');
    await p.click('#lv-toggle');
    const launch = await (await started).json();
    assert(launch.game, JSON.stringify(launch));
    await p.waitForSelector('.launch-failure');
    await p.click('.launch-failure [data-close]');
    await p.click('#orb-open');
    return path.basename(launch.game.log);
  }
  const attach = async name => {
    const count=requests.length;
    const panel=await p.locator('#assistant-window').elementHandle();
    const form=await p.locator('#adjust').elementHandle();
    await p.click('#orb-tools');
    await p.click('#orb-context-tools [data-diagnosis]');
    await ref.locator('b[title$="'+name+'"]').waitFor();
    assert.equal(requests.length,count);
    assert(await panel.evaluate(el=>el.isConnected&&!el.querySelector('#orb-chat').hidden));
    assert(await form.evaluate(el=>el.isConnected));
    assert(await text.isVisible());
  };
  const result = async (name,symptom,q='')=>{
    const n=await p.locator('.bc-answer').count();
    if(q)await text.fill(q);
    await send.click();
    const answer=p.locator('.bc-answer').nth(n);
    await answer.filter({hasText:symptom}).waitFor();
    await p.waitForSelector('#ai-new:enabled');
    assert((await answer.innerText()).includes(q||'请诊断这份启动日志'));
    assert((await p.locator('.bc-question .orb-quote').last().getAttribute('title')).includes(name));
    const meta=await answer.locator('[data-tool=read_selection]').textContent();
    assert.equal(await answer.locator('[data-tool=diagnose_log]').count(),1);
    const hash=meta.match(/标识\s+([a-f0-9]{12})/)[1];
    const message=requests.at(-1);
    assert.equal(message.context.reference.kind,'log');
    assert.deepEqual(Object.keys(message.context.reference).sort(),['kind','token']);
    assert.equal(message.value,q||'请诊断这份启动日志，说明原因并给出排查建议。');
    assert.equal(message.context.online,false);
    const draft=await (await p.request.get(url+'/api/pack')).json();
    assert(!JSON.stringify(draft.messages).includes(message.context.reference.token));
    assert(!JSON.stringify(draft.messages).includes('hidden-fixture'));
    assert.equal(draft.messages.at(-1)[4].reference.kind,'log');
    assert(!await ref.isVisible());
    return {hash,body:await answer.innerText()};
  };
  const a=await crash();
  const problem='加了光影之后进世界就闪退，我应该先检查什么？';
  await text.fill(problem);
  await attach(a);
  assert.equal(await text.inputValue(),problem);
  await p.click('#orb-remove');
  assert(!await ref.isVisible());
  assert.equal(await text.inputValue(),problem);
  await attach(a);
  await capture('log-attachment');
  const {hash:hashA}=await result(a,'内存不足',problem);
  await capture('log-answer');
  // Follow-up questions keep the conversation but do not reattach the file.
  await text.fill('刚才建议怎么处理？');
  await send.click();
  await p.locator('.bc-answer').last().filter({hasText:'上次建议'}).waitFor();
  assert.equal(requests.at(-1).context.reference,null);
  const b=await crash();
  assert.notEqual(a,b);
  await p.click('#orb-hide');
  const evidence=async (selector, name)=>{
    if(process.env.ATLAS_UI_EVIDENCE)await p.locator(selector).screenshot({
      path:path.join(process.env.ATLAS_UI_EVIDENCE,name+'.png'), animations:'disabled',
    });
  };
  const args=p.locator('#lv-sv-args-row');
  assert.match(await args.innerText(),/自定义 JVM 5 项/);
  for(const width of [1366,360,1024]){
    await p.setViewportSize({width,height:860});
    await args.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    await evidence('#lv-status','log-status-'+width);
    assert.ok(await args.evaluate(el=>{
      const r=el.getBoundingClientRect();
      return [...el.querySelectorAll('span')].every(item=>{
        const box=item.getBoundingClientRect();
        return box.left>=r.left+8&&box.right<=r.right-8&&box.height>0;
      });
    }));
  }
  await p.setViewportSize({width:1366,height:860});
  assert.equal(await p.locator('#lv-status #lv-log-text').count(),0);
  await p.click('#lv-log-toggle');
  await p.waitForSelector('#modal[open] #lv-log-text');
  await log.filter({hasText:'UnsupportedClassVersionError'}).waitFor();
  assert(!(await log.textContent()).includes('OutOfMemoryError'));
  await evidence('#modal','log-viewer');
  // The site-wide selection menu must keep the same scoped, redacted attachment.
  const row=n=>p.locator('#lv-log-text [data-line="'+n+'"]');
  const point=await row(13).boundingBox();
  await row(13).evaluate(el=>window.getSelection().selectAllChildren(el));
  await p.mouse.click(point.x+90,point.y+8,{button:'right'});
  const selectedLog=p.waitForRequest(r=>r.url().endsWith('/launch/logs/selection'));
  await p.click('#orb-quote-menu [data-action=quote]');
  const quoted=(await selectedLog).postDataJSON();
  assert.deepEqual(quoted.numbers,[13]);
  assert.ok(!JSON.stringify(quoted).includes('hidden-fixture'));
  await p.waitForSelector('#orb-reference .orb-log');
  await p.click('#orb-remove');
  await p.fill('#adjust textarea','这几行说明什么？');
  const beforePick=requests.length;
  await p.click('#orb-pick');
  await row(12).click();
  await row(14).click();
  assert.equal(await log.locator('[aria-selected=true]').count(),2);
  await p.keyboard.press('Escape');
  assert.ok(await p.isVisible('#modal[open] #lv-log-text'));
  assert.ok(!await ref.isVisible());
  await p.click('#orb-pick');
  const begin=await row(12).boundingBox(),end=await row(14).boundingBox();
  await p.mouse.move(begin.x+90,begin.y+8);
  await p.mouse.down();
  await p.mouse.move(end.x+120,end.y+12,{steps:8});
  await p.mouse.up();
  assert.equal(await log.locator('[aria-selected=true]').count(),3);
  await evidence('#modal','log-selection');
  const selection=p.waitForResponse(r=>r.url().endsWith('/launch/logs/selection'));
  await p.click('#lv-log-pick [data-confirm]');
  const selected=await selection;
  assert.ok(selected.ok(),await selected.text());
  const payload=selected.request().postDataJSON();
  assert.deepEqual(payload.numbers,[12,13,14]);
  assert.equal(payload.source,b);
  assert.ok(!JSON.stringify(payload).includes('hidden-fixture'));
  await ref.filter({hasText:'第 12–14 行'}).waitFor();
  assert.equal(requests.length,beforePick);
  assert.equal(await text.inputValue(),'这几行说明什么？');
  await capture('log-excerpt');
  await p.click('#close-modal');
  await p.waitForSelector('body > #assistant-root #orb-reference .orb-log');
  await result('第 12–14 行','选中日志已核对','这几行说明什么？');
  await p.click('#orb-hide');
  await p.click('#lv-log-toggle');
  await row(12).waitFor();
  await p.setViewportSize({width:360,height:670});
  await p.click('#orb-open');
  await p.click('#orb-pick');
  await row(12).click();
  await row(14).click({modifiers:['Shift']});
  assert.equal(await log.locator('[aria-selected=true]').count(),3);
  await evidence('#modal','log-mobile');
  assert.ok(await p.locator('#lv-log-text').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await p.click('#lv-log-pick [data-cancel]');
  await p.click('#orb-hide');
  await p.click('#close-modal');
  await p.setViewportSize({width:1366,height:860});
  await p.click('#orb-open');
  await attach(b);
  await text.fill('新启动又遇到其他问题');
  await p.click('#ai-new');
  await ref.waitFor({state:'hidden'});
  assert.equal(await text.inputValue(),'');
  await p.click('#orb-history');
  await p.click('#ai-thread-list button:not([aria-current])');
  await ref.locator('b[title$="'+b+'"]').waitFor();
  assert.equal(await text.inputValue(),'新启动又遇到其他问题');
  const {hash:hashB}=await result(b,'Java 版本不匹配','新启动又遇到其他问题');
  assert.notEqual(hashA,hashB);

  // A late response to an abandoned selection must not overwrite a later one.
  let release, fetched;
  const hold=new Promise(resolve=>{release=resolve});
  const ready=new Promise(resolve=>{fetched=resolve});
  await p.route('**/launch/logs/attachment',async route=>{
    const response=await route.fetch();fetched();
    await hold;
    await route.fulfill({response}).catch(()=>{});
  },{times:1});
  await p.click('#orb-tools');
  await p.click('#orb-context-tools [data-diagnosis]');
  await ready;
  assert(await send.isDisabled());
  const c=await crash();
  try{await attach(c)}finally{release()}
  await result(c,'Mod 依赖');

  // Replace the selected snapshot with a manually picked file.
  await attach(c);
  await p.click('[data-log-pick]');
  await ref.filter({hasText:'other.log'}).waitFor();
  await result('other.log','内存不足');

  // File fallback. Two uploads of latest.log must have distinct evidence.
  const upload=async(line,expected)=>{
    const buffer=Buffer.from('username=hidden-fixture-player\ncommand=hidden-fixture-command\n[main/INFO]: --accessToken hidden-fixture-token\n[main/INFO]: Authorization: Bearer hidden-fixture-token\n[main/INFO]: [CHAT] hidden-fixture-chat\n'+line+'\n');
    const hash=createHash('sha256').update(buffer).digest('hex').slice(0,12);
    await p.setInputFiles('#orb-log-file',{name:'latest.log',mimeType:'text/plain',buffer});
    await ref.filter({hasText:'latest.log'}).waitFor();
    const sample=await result('latest.log',expected);
    assert.equal(sample.hash,hash);
    return sample.body;
  };
  const mismatch=await upload(
    "[main/INFO]: OpenGL version: 4.6\n[main/ERROR]: Mod 'Iris' (iris) 1.7.4 requires version 0.5.11 "+
    "of mod 'Sodium' (sodium), but only the wrong version is present: 0.5.13!",'版本冲突');
  assert(mismatch.includes('Iris')&&mismatch.includes('Sodium')&&!mismatch.includes('驱动'));
  const graphics=await upload('[main/ERROR]: GLFW error 65542: WGL: unsupported OpenGL','驱动');
  assert(!graphics.includes('Iris')&&!graphics.includes('版本冲突'));
  const outsider=await p.context().browser().newContext();
  try{
    const endpoint=url+'/api/launch/logs/attachment';
    assert.equal((await outsider.request.post(endpoint)).status(),401);
    await outsider.request.post(url+'/api/auth/login',{data:{username:'bob',password:'Bob12345!'}});
    const stolen=await outsider.request.post(url+'/api/pack/action',{data:{
      ...requests.at(-1),op:'chat',thread_id:'main',request_id:'copied-token'
    }});
    assert.equal(stolen.status(),409);
    assert.match((await stolen.json()).detail,/日志引用已失效/);
  }finally{await outsider.close()}
  assert.deepEqual(errors,[]);
  console.log('PASS chat-only attachment, edited prompt, follow-up, isolation, stable selection, stale replies and redaction.');
}

(async()=>{
  const browser = await launchBrowser();
  try {
    await check(await browser.newPage({viewport:{width:1366,height:860},reducedMotion:'reduce',locale:'zh-CN'}));
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
