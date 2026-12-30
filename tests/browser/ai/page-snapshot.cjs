const assert = require('node:assert/strict');
const {launchBrowser} = require('../runtime.cjs');

(async () => {
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({viewport:{width:1366,height:840}});
    const requests = [], errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('request', r => {
      if (r.url().endsWith('/api/pack/chat-stream')) requests.push(r.postDataJSON());
    });
    page.setDefaultTimeout(7000);
    await page.goto(process.env.SOCIAL_TEST_URL);
    await page.fill('#username', 'bob');
    await page.fill('#password', 'Bob12345!');
    await page.click('#login-form button');
    await page.waitForSelector('.portal-hero');
    await page.click('#orb-open');
    await page.waitForSelector('#adjust button[type=submit]:enabled');
    const brand = '.rail-head .brand';
    const shot = async target => {
      await page.click('#orb-pick');
      if (target) {
        await page.hover(target);
        await page.waitForSelector(brand + '.orb-highlight');
        assert.match(await page.innerText('.orb-pick-bar'), /截取当前网页/);
        await page.click(target);
      } else {
        await page.keyboard.press('Shift+Tab');
        await page.keyboard.press('Enter');
      }
      await page.click('.orb-crop [data-ok]');
      await page.waitForSelector('#orb-remove');
      assert.equal(await page.locator('#orb-crop').count(),0);
      assert.match(await page.innerText('#orb-reference'), /网页截图/);
      assert.equal(await page.locator('.orb-highlight').count(), 0);
      assert.equal(requests.length, 0);
      return page.getAttribute('#orb-reference img', 'src');
    };
    const sample = (src,x,y) => page.evaluate(async ([url,left,top]) => {
      const img = new Image();
      img.src = url;
      await img.decode();
      const ctx = document.createElement('canvas').getContext('2d');
      // The transmitted preview is compressed. Map viewport coordinates to image pixels.
      ctx.drawImage(img, Math.floor(left*img.width/innerWidth), Math.floor(top*img.height/innerHeight),
        1, 1, 0, 0, 1, 1);
      return [img.width, img.height, ...ctx.getImageData(0,0,1,1).data.slice(0,3)];
    }, [src,x,y]);
    const first = await shot(brand + ' .vx-brand-cube');
    assert.deepEqual((await sample(first, 60, 40)).slice(0,2), [896,Math.round(840*896/1366)]);
    assert.ok(Buffer.from(first.split(',')[1],'base64').length <= 384*1024);
    if (process.env.ATLAS_UI_EVIDENCE) {
      require('node:fs').writeFileSync(require('node:path').join(process.env.ATLAS_UI_EVIDENCE,'web-shot.jpg'),
        Buffer.from(first.split(',')[1],'base64'));
    }
    await page.fill('#adjust textarea','保留草稿');
    for(const close of ['cancel','Escape']){
      await page.click('#orb-pick');
      await page.click(brand);
      await page.waitForSelector('.orb-crop[open]');
      if(close==='cancel')await page.click('.orb-crop [data-cancel]');
      else await page.keyboard.press('Escape');
      await page.waitForSelector('#assistant-window');
      assert.equal(await page.inputValue('#adjust textarea'),'保留草稿');
      assert.equal(await page.getAttribute('#orb-reference img','src'),first);
    }
    await page.click('#orb-remove');
    // A colored marker below the fold lets us check scroll offset and private fields.
    await page.evaluate(() => {
      const marker = document.createElement('div');
      marker.id = 'test-region';
      marker.style.cssText = 'position:absolute;top:980px;left:60px;width:150px;height:70px;background:#ff00ff;z-index:100';
      marker.innerHTML = '<input type="password" value="dummy" style="background:#00ff00;width:100%;height:100%">';
      document.querySelector('#content').append(marker);
      marker.scrollIntoView({block:'center',behavior:'instant'});
    });
    const scrolled = await shot(brand + ' > div:not(.vx-brand-cube)');
    const rect = await page.locator('#test-region').boundingBox();
    const [, , red, green, blue] = await sample(scrolled, rect.x+55, rect.y+30);
    assert.ok(red > 220 && green < 30 && blue > 220, 'Scrolled viewport should omit the password field');
    await page.click('#orb-remove');
    // Start on a field and drag backwards. Adjust the frozen crop before
    // confirming. Mutations behind the dialog must not affect the upload.
    await page.click('#orb-pick');
    await page.mouse.move(rect.x+130,rect.y+60);
    await page.mouse.down();
    await page.mouse.move(rect.x+10,rect.y+10,{steps:8});
    const region=await page.locator('.orb-spotlight').boundingBox();
    assert.equal(region.width,120);
    assert.equal(region.height,50);
    await page.mouse.up();
    await page.waitForSelector('.orb-crop[open]');
    assert.equal(await page.locator('#orb-remove').count(),0);
    assert.equal(await page.locator('.orb-region [data-grip]').count(),8);
    const move=async (selector,dx,dy)=>{
      const box=await page.locator(selector).boundingBox();
      const x=box.x+box.width/2,y=box.y+box.height/2;
      await page.mouse.move(x,y);
      await page.mouse.down();
      await page.mouse.move(x+dx,y+dy,{steps:6});
      await page.mouse.up();
    };
    const size=()=>page.innerText('.orb-crop-foot small');
    assert.equal(await size(),'120 × 50');
    await move('[data-grip=e]',10,0);
    assert.equal(await size(),'130 × 50');
    await move('[data-grip=nw]',10,10);
    assert.equal(await size(),'120 × 40');
    const before=await page.locator('.orb-region').boundingBox();
    await move('.orb-region',5,-5);
    const after=await page.locator('.orb-region').boundingBox();
    assert.ok(Math.abs(after.x-before.x-5)<1 && Math.abs(after.y-before.y+5)<1);
    await page.locator('#test-region').evaluate(el=>el.style.background='black');
    await page.keyboard.press('Enter');
    await page.waitForSelector('#orb-remove');
    const cropped=await page.getAttribute('#orb-reference img','src');
    const [w,h,r,g,b]=await sample(cropped,680,420);
    assert.deepEqual([w,h],[120,40]);
    assert.ok(r>220 && g<30 && b>220);
    assert.equal(await page.locator('.orb-spotlight').count(),0);
    assert.equal(requests.length,0);
    await page.click('#orb-remove');
    await page.setViewportSize({width:390,height:844});
    const mobile = await shot(brand + ' .vx-brand-cube');
    assert.deepEqual((await sample(mobile, 10, 10)).slice(0,2), [390,844]);
    await page.click('#orb-remove');
    await page.setViewportSize({width:1366,height:840});
    const keyboard = await shot();
    await page.fill('#adjust textarea','请解释这个网页');
    const response = page.waitForResponse(r => r.url().endsWith('/api/pack/chat-stream'));
    await page.press('#adjust textarea','Enter');
    assert.ok((await response).ok());
    assert.equal(requests.length, 1);
    assert.equal(requests[0].context.reference.kind, 'image');
    assert.ok(requests[0].context.reference.image === keyboard);
    await page.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
    await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}));
    await page.click('#orb-pick');
    await page.hover('#create-post');
    await page.mouse.down();
    await page.mouse.move(780,390,{steps:5});
    await page.keyboard.press('Escape');
    await page.mouse.up();
    assert.equal(await page.locator('#post-form,.orb-spotlight,#orb-crop').count(),0);
    await page.click('#orb-pick');
    // An unregistered element added after picking starts, including nested
    // private content, hidden text, and an icon-only control.
    await page.evaluate(()=>{
      const panel=document.createElement('section');
      panel.id='picker-probe';
      panel.innerHTML='<button aria-label="检查版本"><span aria-hidden="true">?</span></button>'+
        '<p>当前版本 1.20.1</p><input value="private"><textarea>secret</textarea>'+
        '<b hidden>hidden</b><span style="display:none">invisible</span>'+
        '<div data-private>nested secret</div><span contenteditable>editing</span>';
      panel.style.cssText='position:fixed;top:160px;left:300px;background:white;z-index:100';
      panel.querySelector('button').onclick=()=>{window.probeClicked=true};
      document.querySelector('#content').append(panel);
    });
    const probe=page.locator('#picker-probe button');
    await probe.hover();
    await page.waitForSelector('#picker-probe button.orb-highlight');
    await page.keyboard.press('ArrowUp');
    assert.ok(await page.isVisible('#picker-probe.orb-highlight'));
    await page.keyboard.press('ArrowDown');
    await page.waitForSelector('#picker-probe button.orb-highlight');
    await page.keyboard.press('ArrowUp');
    await probe.click({button:'right'});
    await page.waitForSelector('#orb-reference b');
    assert.equal(await page.evaluate(()=>!!window.probeClicked),false);
    assert.equal(await page.locator('#orb-crop,#orb-quote-menu,.orb-spotlight').count(),0);
    await page.click('#orb-reference summary');
    assert.equal(await page.innerText('.orb-text-preview'),'检查版本\n当前版本 1.20.1');
    assert.equal(requests.length,1);
    await page.fill('#adjust textarea','说明这个区域');
    const sent=page.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
    await page.press('#adjust textarea','Enter');
    assert.ok((await sent).ok());
    assert.deepEqual(requests[1].context.reference,{kind:'text',text:'检查版本\n当前版本 1.20.1'});
    await page.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
    await page.locator('#picker-probe').evaluate(async panel=>{
      const c=document.createElement('canvas');
      c.width=96;c.height=72;
      const ctx=c.getContext('2d');
      ctx.fillStyle='#ff00ff';ctx.fillRect(0,0,c.width,c.height);
      panel.innerHTML='<img alt=""><p>林地里的方块</p><div data-private>隐藏说明<img></div>';
      const photo=panel.querySelector('img');
      photo.src=c.toDataURL();
      await photo.decode();
    });
    const pickPhoto=async parent=>{
      await page.click('#orb-pick');
      const photo=page.locator('#picker-probe > img');
      await photo.hover();
      if(parent)await page.keyboard.press('ArrowUp');
      await photo.click({button:'right'});
      await page.waitForSelector('.orb-crop[open]');
      assert.equal(await page.innerText('.orb-crop-foot small'),'96 × 72');
      await page.click('.orb-crop [data-ok]');
      await page.waitForSelector('#orb-reference img');
    };
    await pickPhoto(false);
    assert.equal(await page.locator('#orb-text-only').count(),0);
    const preview=await page.getAttribute('#orb-reference img','src');
    assert.match(preview,/^data:image\/jpeg/);
    await pickPhoto(true);
    await page.click('#orb-text-only');
    assert.equal(await page.locator('#orb-reference img.orb-thumb').count(),0);
    assert.equal(await page.innerText('#orb-reference b'),'「林地里的方块」');
    await pickPhoto(true);
    await page.click('#orb-reference summary');
    assert.equal(await page.innerText('.orb-text-preview'),'林地里的方块');
    assert.equal(requests.length,2);
    await page.fill('#adjust textarea','结合图文解释');
    const mixed=page.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
    await page.press('#adjust textarea','Enter');
    assert.ok((await mixed).ok());
    assert.deepEqual(requests[2].context.reference,{
      kind:'image',image:preview,text:'林地里的方块',use_vision:true,
    });
    await page.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
    assert.equal(await page.innerText('#bc-error'),'');
    // Each attachment has its own crop and deletion state. Private children
    // never enter the gallery, and only confirmed bytes reach chat.
    await page.locator('#picker-probe').evaluate(async panel=>{
      panel.replaceChildren();
      panel.style.cssText+=';display:flex;gap:8px;background:white';
      for(const color of ['red','lime','blue','magenta','black']){
        const canvas=document.createElement('canvas');
        canvas.width=160;canvas.height=120;
        const ctx=canvas.getContext('2d');
        ctx.fillStyle=color;ctx.fillRect(0,0,160,120);
        const img=new Image();
        img.src=canvas.toDataURL();
        if(color==='black')img.setAttribute('data-private','');
        panel.append(img);
        await img.decode();
      }
      panel.append('对比建筑');
    });
    await page.click('#orb-pick');
    const left=page.locator('#picker-probe img').first();
    await left.hover();
    await page.waitForSelector('#picker-probe img.orb-highlight');
    await page.keyboard.press('ArrowUp');
    await left.click({button:'right'});
    const tiles=page.locator('.orb-gallery-item');
    const attach=page.locator('.orb-gallery [data-attach]:enabled');
    await attach.waitFor();
    assert.equal(await tiles.count(),4);
    const previews=()=>tiles.locator('img').evaluateAll(imgs=>imgs.map(i=>i.src));
    const originals=await previews();
    await tiles.nth(1).locator('[data-delete]').click();
    assert.deepEqual(await previews(),[originals[0],originals[2],originals[3]]);
    const crop=async (index,dx,dy)=>{
      await tiles.nth(index).locator('[data-crop]').click();
      await page.waitForSelector('.orb-crop[open]');
      await move('[data-grip=se]',dx,dy);
      const expected=await size();
      await page.click('.orb-crop [data-ok]');
      await page.waitForSelector('.orb-crop',{state:'detached'});
      return expected;
    };
    assert.equal(await crop(0,-40,-20),'120 × 100');
    assert.equal(await crop(2,-20,-40),'140 × 80');
    await tiles.first().locator('[data-crop]').click();
    assert.equal(await size(),'120 × 100');
    await page.click('.orb-crop [data-full]');
    await page.click('.orb-crop [data-cancel]');
    await page.waitForSelector('.orb-crop',{state:'detached'});
    const final=await previews();
    assert.notEqual(final[0],originals[0]);
    assert.equal(final[1],originals[2]);
    assert.notEqual(final[2],originals[3]);
    await attach.click();
    await page.waitForSelector('.orb-strip');
    await page.locator('[data-remove-image]').nth(1).click();
    assert.equal(await page.locator('.orb-strip img').count(),2);
    assert.equal(requests.length,3);
    await page.fill('#adjust textarea','对比两张图片');
    const batch=page.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
    await page.press('#adjust textarea','Enter');
    assert.ok((await batch).ok());
    const group=requests[3].context.reference;
    assert.equal(group.kind,'images');
    assert.equal(group.text,'对比建筑');
    assert.deepEqual(group.images.map(({cropped})=>cropped),[true,true]);
    assert.ok(group.images.length===2 && group.images[0].image===final[0] && group.images[1].image===final[2]);
    await page.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
    assert.equal(await page.innerText('#bc-error'),'');
    const local=originals.slice(0,2).map((src,i)=>({
      name:i+'.jpg',mimeType:'image/jpeg',buffer:Buffer.from(src.split(',')[1],'base64'),
    }));
    await page.setInputFiles('#orb-file',local);
    await attach.waitFor();
    assert.equal(await tiles.count(),2);
    await attach.click();
    await page.waitForSelector('.orb-strip');
    await page.setInputFiles('#orb-file',local[0]);
    await page.click('.orb-crop [data-ok]');
    await page.locator('.orb-strip img').nth(2).waitFor();
    await page.click('#orb-remove');
    assert.equal(requests.length,4);
    assert.deepEqual(errors, []);
    console.log('PASS screenshots, single and multiple attachments, independent crops, deletion, ordered payload, uploads and privacy');
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e);process.exitCode=1});
