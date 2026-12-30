// Real post, attachment, and pointer events on the isolated browser test server.
const assert = require('node:assert/strict');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;
assert.match(url || '', /^http:\/\/127\.0\.0\.1:\d+$/);

async function uploadAlbum(page) {
  const request = page.request;
  assert((await request.post(url + '/api/auth/login', {data: {username:'alice',password:'Alice123!'}})).ok());
  await page.goto(url);
  const media_ids = [];
  for (const [width, height] of [[1920, 1080], [900, 1600]]) {
    const png = await page.evaluate(([w,h]) => {
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      for (const [i, fill] of ['#4f7d38', '#5b8099', '#dfa94d', '#af5248'].entries()) {
        ctx.fillStyle = fill;
        ctx.fillRect((i%2)*w/2, Math.floor(i/2)*h/2, w/2, h/2);
      }
      return canvas.toDataURL().split(',')[1];
    }, [width, height]);
    const response = await request.post(url + '/api/media', {multipart: {
      file:{name:'edges.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')},
    }});
    assert(response.ok());
    media_ids.push((await response.json()).id);
  }
  const post = await request.post(url + '/api/posts', {data:{content:'图片边界测试', media_ids}});
  assert(post.ok());
  return (await post.json()).id;
}

async function verify(page) {
  const id = await uploadAlbum(page);
  await page.reload();
  const card = page.locator(`[data-post-id="${id}"]`);
  // The collapsed cover is a single DOM image. Select the whole post to
  // attach both photos and its caption without the author's avatar.
  await page.click('#orb-open');
  await page.click('#orb-pick');
  const cover=card.locator('[data-photo]');
  await cover.hover();
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('ArrowUp');
  assert.ok(await card.evaluate(el=>el.classList.contains('orb-highlight')));
  await cover.click({button:'right'});
  await page.waitForSelector('.orb-gallery [data-attach]:enabled');
  assert.equal(await page.locator('.orb-gallery-item').count(),2);
  await page.click('.orb-gallery summary');
  assert.equal(await page.innerText('.orb-gallery details div'),'图片边界测试');
  await page.click('.orb-gallery [data-cancel]');
  await page.click('#orb-hide');
  await card.locator('[data-photo]').click();
  const stage = page.locator('#lb-stage');
  const img = page.locator('#lb-img');
  const ready = async () => {
    await img.evaluate(node => node.decode());
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  };
  const edges = () => stage.evaluate(el => {
    const view = el.getBoundingClientRect();
    const photo = el.querySelector('img').getBoundingClientRect();
    return {left:photo.left-view.left, right:view.right-photo.right,
      top:photo.top-view.top, bottom:view.bottom-photo.bottom};
  });
  function centered(bounds) {
    assert(Math.abs(bounds.left-bounds.right)<1 && Math.abs(bounds.top-bounds.bottom)<1, JSON.stringify(bounds));
    assert(bounds.left>=-1 && bounds.top>=-1);
  }
  await ready();
  centered(await edges());
  assert.equal(await page.innerText('#lb-idx'),'1 / 2');
  const frame = await stage.boundingBox();
  const cx = frame.x+frame.width/2, cy = frame.y+frame.height/2;
  await page.mouse.move(cx-70,cy-40);
  const anchor = () => img.evaluate((el, p) => {
    const b = el.getBoundingClientRect();
    return [(p.x-b.left)/b.width,(p.y-b.top)/b.height];
  }, {x:cx-70,y:cy-40});
  const start = await anchor();
  await page.mouse.wheel(0,-120);
  await page.getByText('115%',{exact:true}).waitFor();
  const end = await anchor();
  assert(Math.abs(start[0]-end[0])<0.002);
  await page.click('#lb-reset');
  for (let i=0; i<10; ++i) await page.click('#lb-in');
  assert.equal(await page.innerText('#lb-scale'),'350%');
  for (const [dx,dy] of [[1,1],[-1,1],[-1,-1],[1,-1]]) {
    await page.mouse.move(cx,cy);
    await page.mouse.down();
    await page.mouse.move(cx+dx*frame.width*3,cy+dy*frame.height*3,{steps:6});
    await page.mouse.up();
    const b = await edges();
    assert(Math.abs(dx>0?b.left:b.right)<1 && Math.abs(dy>0?b.top:b.bottom)<1, JSON.stringify(b));
    assert(Object.values(b).every(offset => offset<=1));
  }
  await page.click('#lb-next');
  await ready();
  assert.equal(await page.innerText('#lb-scale'),'100%');
  assert.equal(await page.innerText('#lb-idx'),'2 / 2');
  centered(await edges());
  await page.keyboard.press('ArrowLeft');
  await ready();
  assert.equal(await page.innerText('#lb-idx'),'1 / 2');
  await stage.dblclick();
  assert.equal(await page.innerText('#lb-scale'),'200%');
  await page.setViewportSize({width:390,height:844});
  await ready();
  const narrow = await stage.boundingBox();
  const cdp = await page.context().newCDPSession(page);
  const touch = (type, ...offsets) => cdp.send('Input.dispatchTouchEvent', {type,
    touchPoints:offsets.map((dx,id)=>({id,x:narrow.x+narrow.width/2+dx,y:narrow.y+narrow.height/2}))});
  await touch('touchStart',0);
  await touch('touchMove',95);
  await touch('touchEnd');
  await ready();
  const moved = await edges();
  assert(moved.left-moved.right>150, JSON.stringify(moved));
  await touch('touchStart',-30,30);
  await touch('touchMove',-60,60);
  await touch('touchEnd');
  await page.getByText('350%',{exact:true}).waitFor();
  await page.click('#lb-reset');
  centered(await edges());
  await page.keyboard.press('Escape');
  await stage.waitFor({state:'hidden'});
  await card.locator('.post-open').click();
  await page.locator('.story-detail [data-photo]').nth(1).click();
  await ready();
  assert.equal(await page.innerText('#lb-idx'),'2 / 2');
  await page.keyboard.press('=');
  assert.equal(await page.innerText('#lb-scale'),'125%');
  await page.keyboard.press('0');
  centered(await edges());
  for(const [width,height] of [[320,640],[844,390],[1280,720]]){
    await page.setViewportSize({width,height});
    await ready();
    assert(await page.locator('#modal').evaluate(m => m.scrollWidth<=m.clientWidth+1 && m.scrollHeight<=m.clientHeight+1));
    centered(await edges());
  }
  await page.click('#close-modal');
  assert.equal(await stage.isVisible(),false);
}

(async()=>{
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({viewport:{width:1440,height:940},hasTouch:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror', e=>errors.push(e.message));
    await page.route('**/*',r=>new URL(r.request().url()).origin===url ? r.continue() : r.abort());
    page.setDefaultTimeout(6000);
    await verify(page);
    assert.deepEqual(errors,[]);
    console.log('PASS photo pan, all four corners, zoom anchor, touch, reset, navigation and resize.');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
