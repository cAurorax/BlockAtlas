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
      await page.waitForSelector('#orb-crop');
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
    await page.click('#orb-crop');
    await page.click('.orb-crop [data-ok]');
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
    assert.deepEqual(errors, []);
    console.log('PASS brand icon, text and keyboard screenshot, crop, remove, explicit image submission');
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e);process.exitCode=1});
