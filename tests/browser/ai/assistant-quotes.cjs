const assert = require('node:assert/strict');

// Real text drags, right clicks and page navigation. Never touch the system clipboard.
module.exports = async function testQuotes(browser, url) {
  const p = await browser.newPage({viewport:{width:1440,height:900},locale:'zh-CN'});
  p.setDefaultTimeout(5500);
  const errors = [], requests = [];
  p.on('pageerror', error => errors.push(error.message));
  p.on('request', req => {
    if (req.url().endsWith('/api/pack/chat-stream')) requests.push(req.postDataJSON());
  });
  const menu = '#orb-quote-menu';
  const action = name => p.locator(menu + ' [data-action=' + name + ']');
  const chip = p.locator('#orb-reference b');
  const click = selector => p.locator(selector).first().click();
  const drag = async (selector, from, to) => {
    const node = p.locator(selector).first();
    await node.evaluate(el => el.scrollIntoView({block:'center',behavior:'instant'}));
    const [a,b] = await node.evaluate((el,offsets) => offsets.map(offset => {
      const range = document.createRange();
      range.setStart(el.firstChild,offset);
      range.collapse(true);
      const rect = range.getBoundingClientRect();
      return [rect.left,rect.top+rect.height/2];
    }),[from,to]);
    await p.mouse.move(...a);
    await p.mouse.down();
    await p.mouse.move(...b,{steps:10});
    await p.mouse.up();
    return a;
  };
  try {
    await p.goto(url);
    await p.fill('#username','bob');
    await p.fill('#password','Bob12345!');
    await click('#login-form button');
    await p.waitForSelector('.portal-hero');
    await p.evaluate(() => {
      navigator.clipboard.writeText = async value => { window.testClipboard=value; };
      navigator.clipboard.readText = async () => window.testClipboard;
    });
    const quote = '区块加载器\n末地传送门';
    const post = {title:'引用测试', content:'开头\n'+quote+'\n结尾',visibility:'private'};
    assert.ok((await p.request.post(url+'/api/posts',{data:post})).ok());
    await p.goto(url+'/#mine');
    await p.locator('.post-open').filter({hasText:post.title}).waitFor();
    await click('#orb-open');
    await click('#orb-pick');
    const title = p.locator('.journal-card h3.post-text').first();
    await title.hover();
    if (process.env.ATLAS_UI_EVIDENCE) await p.locator('.journal-card').first().screenshot({
      path:process.env.ATLAS_UI_EVIDENCE+'/quote-title.png',
    });
    assert.equal(await title.evaluate(el=>getComputedStyle(el).outlineWidth),'1px');
    assert.ok(await p.isVisible('.journal-card .orb-highlight'));
    await p.keyboard.down('Shift');
    await drag('.post-excerpt',3,3+quote.length);
    await p.keyboard.up('Shift');
    await chip.waitFor();
    assert.equal(await chip.textContent(),'「'+quote+'」');
    assert.equal(requests.length,0);
    await p.fill('#adjust textarea','解释选中名词');
    const response = p.waitForResponse(r=>r.url().endsWith('/api/pack/chat-stream'));
    await p.press('#adjust textarea','Enter');
    assert.ok((await response).ok());
    await p.waitForSelector('#orb-chat[aria-busy=false]',{state:'attached'});
    assert.deepEqual(requests[0].context.reference,{kind:'text',text:quote});
    await click('#orb-hide');
    await title.locator('a').click();
    await p.waitForSelector('.journal-copy p');
    const [x,y] = await drag('.journal-copy p',3,3+quote.length);
    await p.mouse.click(x+3,y,{button:'right'});
    if (process.env.ATLAS_UI_EVIDENCE) await p.locator(menu).screenshot({
      path:process.env.ATLAS_UI_EVIDENCE+'/quote-menu.png',
    });
    await action('copy').click();
    assert.equal(await p.evaluate(()=>window.testClipboard),quote);
    await p.mouse.click(x+3,y,{button:'right'});
    await action('quote').click();
    await chip.waitFor();
    assert.equal(await chip.textContent(),'「'+quote+'」');
    assert.equal(requests.length,1);
    await click('#orb-remove');
    await click('#orb-hide');
    await click('#rail-nav [data-view=friends]');
    await p.fill('#friend-filter','甲乙丙');
    await p.locator('#friend-filter').evaluate(el=>el.setSelectionRange(1,2));
    await p.keyboard.press('Shift+F10');
    await action('paste').click();
    assert.equal(await p.inputValue('#friend-filter'),'甲'+quote.replace('\n','')+'丙');
    await p.locator('#friend-filter').evaluate(el=>el.setSelectionRange(1,6));
    await p.keyboard.press('Shift+F10');
    await p.keyboard.press('End');
    await p.keyboard.press('Enter');
    await chip.waitFor();
    assert.equal(await chip.textContent(),'「区块加载器」');
    await click('#orb-remove');
    await click('#orb-hide');
    await click('#hud-search-btn');
    await p.fill('#hud-q-input','合成配方');
    await p.locator('#hud-q-input').evaluate(el=>el.select());
    await p.keyboard.press('Shift+F10');
    await action('quote').click();
    await p.locator('#modal[open] #orb-reference b').filter({hasText:'合成配方'}).waitFor();
    assert.equal(await p.inputValue('#hud-q-input'),'合成配方');
    await click('#close-modal');
    await p.locator('body > #assistant-root #orb-reference b').waitFor();
    await click('#orb-hide');
    await click('#rail-nav [data-view=library]');
    const paragraph='.resource[data-preview=jei] > p';
    await p.waitForSelector(paragraph);
    const excerpt=(await p.locator(paragraph).textContent()).slice(0,6);
    const [left,top] = await drag(paragraph,0,6);
    assert.equal(await p.evaluate(()=>location.hash),'#library');
    await p.mouse.click(left+3,top,{button:'right'});
    await action('quote').click();
    await chip.filter({hasText:excerpt.trim()}).waitFor();
    assert.equal(await chip.textContent(),'「'+excerpt.trim()+'」');
    await click('#orb-hide');
    await p.setViewportSize({width:360,height:720});
    // The menu closes on resize. Let the pending viewport event run before opening it.
    await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>resolve())));
    await p.mouse.click(337,704,{button:'right'});
    const rect = await p.locator(menu).boundingBox();
    assert.ok(rect && rect.x+rect.width<=360 && rect.y+rect.height<=720);
    assert.ok(await action('quote').isDisabled());
    await p.keyboard.press('Escape');
    assert.equal(await p.locator(menu).count(),0);
    assert.deepEqual(errors,[]);
    console.log('PASS title/paragraph selection, multiline quote, copy & paste, keyboard and mobile context menu.');
  } finally { await p.close(); }
};
