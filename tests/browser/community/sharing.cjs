// Sharing and reloading presets, using two real, isolated browser sessions.
const assert = require('node:assert/strict');

module.exports = async function sharing(p, capture) {
  const url = new URL(p.url()).origin;
  const browser = p.context().browser();
  const bob = await browser.newPage({viewport:{width:1200,height:840}, reducedMotion:'reduce', locale:'zh-CN'});
  bob.setDefaultTimeout(7000);
  const errors = [];
  bob.on('pageerror', e => errors.push(e.message));
  try {
    const selection=await p.request.post(url+'/api/pack/shaders',{data:{project_id:'sky'}});
    assert.ok(selection.ok(),await selection.text());
    await p.click('#rail-nav [data-view=bench]');
    // Iris requires Sodium. Non-resource scopes must render that edge without a focused Mod.
    await p.click('#conflict-map');
    for (const scope of ['draft', 'catalog', 'draft']) {
      await p.click('[data-graph-scope="' + scope + '"]');
      await p.waitForSelector('.conflict-svg .edge-dep', {state:'attached'});
      assert.equal(await p.locator('.node[data-slug=fabric-api]').count(), 0);
      await p.click('.node[data-slug=iris]');
      assert.match(await p.innerText('#conflict-detail'), /必需依赖：Sodium/);
    }
    await p.click('#close-modal');
    await p.click('#preset-save-btn');
    await p.fill('#preset-name', '周末生存');
    await p.fill('#preset-note', '一起建设村庄');
    await p.click('#preset-save-form button');
    const preset = p.locator('[data-preset-load]').filter({hasText:'周末生存'});
    await preset.waitFor();
    const components = await p.locator('#pack-components').elementHandle();
    const loaded = () => p.waitForResponse(r => r.url().endsWith('/load') && r.ok());
    for (const cycle of [1, 2]) {
      await Promise.all([loaded(), preset.click()]);
      await p.waitForSelector('#pack-last:has-text("周末生存")');
      await p.waitForSelector('[data-preset-load]:enabled');
      assert.ok(await components.evaluate(node => node.isConnected), 'cycle ' + cycle);
    }
    await p.click('#share-pack');
    await p.click('#share-pack-dialog [data-share-to="3"]');
    await p.waitForSelector('#share-pack-dialog',{state:'hidden'});

    await bob.goto(url);
    await bob.fill('#username','bob');
    await bob.fill('#password','Bob12345!');
    await bob.click('#login-form button');
    await bob.click('#rail-nav [data-view=friends]');
    await bob.click('[data-chat="2"]');
    const card = bob.locator('.shared-pack').filter({hasText:'周末生存'}).last();
    await card.waitFor();
    assert.match(await card.innerText(), /一起建设村庄/);
    assert.match(await card.innerText(), /1 光影/);
    assert.match(await card.innerText(), /Sky/);
    await card.locator('[data-compare]').click();
    await bob.click('#diff-close');
    const before = await (await bob.request.get(url + '/api/pack')).json();
    await card.locator('[data-import]').click();
    await card.locator('[data-import]:disabled').waitFor();
    await card.getByText('已存为方案').waitFor();
    await capture(bob, 'ui-pack-received');
    await bob.click('.chat-close');
    await bob.click('#rail-nav [data-view=bench]');
    const saved = bob.locator('.preset-chip').filter({hasText:'周末生存'});
    await saved.waitFor();
    assert.equal(await saved.getAttribute('title'), '一起建设村庄');
    assert.deepEqual(await (await bob.request.get(url + '/api/pack')).json(), before);
    await saved.locator('[data-preset-load]').click();
    await bob.waitForSelector('#pack-last:has-text("周末生存")');
    const after = await (await bob.request.get(url + '/api/pack')).json();
    const source = await (await p.request.get(url + '/api/pack')).json();
    assert.deepEqual(after.mods, source.mods);
    assert.ok(after.mods.includes('iris') && after.mods.includes('sodium'));
    assert.deepEqual(after.shaders, ['sky-v1']);
    assert.deepEqual(after.shaders, source.shaders);
    await capture(bob, 'ui-pack-preset');
    const remove = saved.locator('[data-preset-del]');
    await remove.click();
    assert.match(await bob.locator('#modal').innerText(), /周末生存/);
    await bob.click('#modal #cancel');
    assert.ok(await saved.isVisible());
    await remove.click();
    await bob.click('#modal #confirm');
    await saved.waitFor({state:'detached'});
    assert.deepEqual(await (await bob.request.get(url + '/api/pack')).json(), after);
    assert.deepEqual(errors, []);
  } finally {
    await bob.close();
  }
  console.log('PASS repeatable preset selection, two-player sharing, receipt and explicit load.');
};
