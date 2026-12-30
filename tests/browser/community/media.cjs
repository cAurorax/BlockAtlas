const assert = require('node:assert/strict');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
if (!url) throw Error('Run with python -m tests.integration.community.verify_media on an isolated database');
const assets = path.resolve(__dirname, '../../../mc-demo/assets');
const showcase = path.join(assets, 'minecraft-showcase.webm');
const tree = path.join(assets, 'tree.mp4');

async function test(p) {
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  p.setDefaultTimeout(10000);
  const go = route => p.goto(url + '/#' + route);
  const click = selector => p.locator(selector).click();
  const expectText = (selector, text) => p.locator(selector).filter({ hasText: text }).waitFor();
  await p.goto(url);
  await p.fill('#username', 'alice');
  await p.fill('#password', 'Alice123!');
  await click('#login-form button');
  await p.locator('.journal').waitFor();

  const backdrop=await p.locator('.portal-hero').evaluate(el=>getComputedStyle(el,'::before').backgroundImage);
  assert.match(backdrop,/iris-grand-teton/);
  await go('library');
  await click('[data-bm="demo-search"]');
  await p.waitForSelector('[data-bm="demo-search"][aria-pressed=true]');
  await expectText('[data-preview="demo-search"] .res-meta','仅预览版');
  assert.ok(await p.isDisabled('[data-quick-add="demo-search"]'));
  await click('[data-bm="demo-search"]');
  await p.waitForSelector('[data-bm="demo-search"][aria-pressed=false]');
  await p.route('**/library/demo-preview/availability',route=>route.fulfill({
    status:502,json:{detail:'版本服务暂不可用'},
  }),{times:1});
  await go('mod/demo-preview');
  await p.waitForSelector('.mp-hero p button');
  assert.ok(await p.isDisabled('#mp-add'));
  assert.ok(await p.isEnabled('[data-mp-save]'));
  await click('.mp-hero p button');
  await expectText('.mp-meta','仅有预览版');
  await expectText('.mp-prose h2','功能介绍');
  assert.equal(await p.innerText('#mp-project-title'),'资源介绍');
  assert.equal(await p.locator('.mp-project header small,.mp-prose > br').count(),0);
  assert.ok(await p.locator('.mp-prose').evaluate(el=>el.firstElementChild.tagName==='H2'));
  assert.ok(await p.locator('.mp-table th').first().evaluate(el=>{
    const css=getComputedStyle(el);
    return css.color!==css.backgroundColor && css.backgroundColor!=='rgb(247, 249, 244)';
  }));
  assert.equal(await p.locator('.mp-prose script,.mp-prose [onerror],.mp-prose img[src],.mp-prose a[href^="javascript:"]').count(),0);
  assert.equal(await p.locator('.mp-prose a[href^="https:"]').getAttribute('target'),'_blank');
  assert.ok(await p.locator('#mp-back').evaluate(b=>{
    const icon=b.querySelector('img').getBoundingClientRect();
    const label=b.querySelector('span').getBoundingClientRect();
    return label.left-icon.right>=6 && label.right<b.getBoundingClientRect().right;
  }));
  assert.ok(await p.isDisabled('#mp-add'));
  const originalPack=await (await p.request.get(url+'/api/pack')).json();
  await click('[data-mp-save]');
  await p.waitForSelector('[data-mp-save][aria-pressed=true]');
  await p.reload();
  await p.waitForSelector('[data-mp-save][aria-pressed=true]');
  const rejected=await p.request.post(url+'/api/library/quick-add',{data:{slug:'demo-preview'}});
  assert.equal(rejected.status(),422);
  const after=await (await p.request.get(url+'/api/pack')).json();
  assert.deepEqual(after.mods,originalPack.mods);
  await go('librarySaved');
  await p.waitForSelector('[data-preview="demo-preview"]');
  assert.ok(await p.isDisabled('[data-quick-add="demo-preview"]'));
  await click('[data-unbm="demo-preview"]');
  await p.waitForSelector('[data-preview="demo-preview"]',{state:'detached'});
  await go('mod/xaeros-minimap');
  await p.waitForSelector('.mp-prose button');
  assert.ok(await p.isEnabled('#mp-add'));
  await click('#mp-add');
  await expectText('.mp-meta', '已在草稿中');
  await go('mod/journeymap');
  await expectText('.mp-hero h1', 'JourneyMap');
  await expectText('.mp-chips .bad', "Xaero's Minimap");
  assert.match(await p.locator('.mp-shot img').getAttribute('src'), /journeymap/i);

  await go('feed');
  await click('#create-post');
  await p.fill('#post-content', 'media verification');
  await p.selectOption('#post-visibility', 'private');
  async function upload(file) {
    await p.setInputFiles('#post-files', file);
    await p.waitForFunction(() => Number.isFinite(document.querySelector('#previews video')?.duration));
  }
  await upload(showcase);
  assert.equal(await p.locator('#post-markers,#marker-editor-host,.me-item,#marker-auto').count(),0);
  await click('#orb-open');await click('#orb-tools');
  assert.equal(await p.locator('[data-scan],#orb-scan').count(),0);
  await click('#orb-hide');
  await click('[data-remove]');
  await upload(tree);
  const posted = p.waitForResponse(r => r.url().endsWith('/api/posts') && r.request().method() === 'POST');
  await click('#save-post');
  const { id } = await (await posted).json();
  await p.locator('#post-form').waitFor({ state: 'hidden' });
  await go('post/' + id);
  await p.waitForSelector('.vt-track input:enabled');
  assert.equal(await p.locator('[data-vt-seek],.vt-pins,.vt-overlay,.vt-capsules,.vt-auto-pause,[data-jump]').count(),0);
  await click('.vt-big-play');
  await p.waitForFunction(() => document.querySelector('.vt-stage video')?.currentTime > .5, null, {timeout:4000});
  await click('.vt-play-btn');
  const track=p.locator('.vt-track input'), rect=await track.boundingBox();
  await track.click({position:{x:rect.width*.6,y:rect.height/2}});
  const progress=()=>p.locator('video').first().evaluate(v=>v.currentTime/v.duration);
  assert.ok(Math.abs(await progress()-.6)<.035);
  await track.press('Home');
  assert.equal(await progress(),0);
  await track.press('End');
  assert.ok(await progress()>.99);
  await track.press('ArrowLeft');
  assert.ok(await progress()<.99);
  await click('.vt-mute-btn');
  assert.ok(await p.locator('.vt-stage video').evaluate(v=>v.muted));
  const volume=p.getByRole('slider',{name:'视频音量'});
  const audio=()=>p.locator('.vt-stage video').evaluate(v=>[v.muted,Math.round(v.volume*100)]);
  assert.equal(await volume.inputValue(),'0');
  const before=await progress();
  const size=await volume.boundingBox();
  await volume.click({position:{x:size.width*.5,y:size.height/2}});
  const sound=await audio();
  assert.ok(!sound[0]&&Math.abs(sound[1]-50)<=2);
  await volume.press('ArrowRight');
  assert.deepEqual(await audio(),[false,sound[1]+1]);
  await volume.press('Home');
  assert.deepEqual(await audio(),[true,0]);
  await click('.vt-mute-btn');
  assert.deepEqual(await audio(),[false,sound[1]+1]);
  assert.equal(await progress(),before);
  await volume.hover();
  if(process.env.ATLAS_UI_EVIDENCE)await p.locator('.vt-rail').screenshot({
    path:path.join(process.env.ATLAS_UI_EVIDENCE,'redstone-volume.png')});
  for(const width of [320,390,520,1366]){
    await p.setViewportSize({width,height:860});
    assert.ok(await p.locator('.vt-rail').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  }
  await click('.vt-fs-btn');
  await p.waitForSelector('.vt-player:fullscreen');
  await volume.press('End');
  assert.deepEqual(await audio(),[false,100]);
  await click('.vt-fs-btn');
  await p.waitForFunction(()=>!document.fullscreenElement);
  const pack = await (await p.request.get(url + '/api/pack')).json();
  assert.ok(!pack.mods.includes('fallingtree')&&!pack.mods.includes('journeymap'));
  await click('#orb-open');await click('#orb-tools');
  assert.equal(await p.locator('[data-vision],#lens-go').count(),0);
  await p.keyboard.press('Escape');
  await p.setInputFiles('#orb-file', showcase);
  await expectText('#bc-error','请选择');
  await p.setInputFiles('#orb-file', 'frontend/images/mod-preview/jei-recipe-gui.png');
  await p.click('.orb-crop [data-ok]');
  await p.waitForSelector('#orb-remove');
  await click('#orb-remove');
  assert.ok(!await p.isVisible('#orb-reference'));
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await launchBrowser();
  try {
    await test(await browser.newPage({ viewport: { width: 1366, height: 860 }, reducedMotion: 'reduce' }));
    console.log('PASS Mod preview, unmarked video upload, HUD controls, direct image attachments and invalid file recovery.');
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
