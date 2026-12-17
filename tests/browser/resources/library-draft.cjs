// Exercise the same seeded draft through the library, preview and workbench.
const assert = require('node:assert/strict');

module.exports = async function libraryDraftChecks(p, capture) {
  const search = '**/api/library/search?*';
  const offline = route => route.abort();
  const draft = p.locator('[data-lib-tab=draft]');
  const saved = p.locator('[data-lib-tab=saved]');
  const sodium = p.locator('.draft-resource[data-preview=sodium]');
  const fabric = p.locator('.draft-resource[data-preview=fabric-api]');
  const viewport = p.viewportSize();
  await p.route(search, offline);
  try {
    await p.click('.sidebar [data-view=library]');
    await p.waitForSelector('[data-quick-add=xaeros-minimap]');
    assert.deepEqual(await p.locator('[data-lib-tab]').evaluateAll(nodes => nodes.map(n => n.dataset.libTab)),
      ['discover','shaders','draft','saved']);
    assert.equal(await p.locator('[data-quick-add=fabric-api]').count(), 0);
    await p.click('[data-preview=fabric-api] h3');
    await p.waitForSelector('#mp-back');
    assert.equal(await p.locator('#mp-add').count(), 0);
    assert.match(await p.innerText('.mp-meta'), /自动安装/);
    assert(await p.isEnabled('[data-mp-save]'));
    await p.click('#mp-back');
    await draft.click();
    await sodium.waitFor();
    assert.equal(await fabric.count(),0);
    assert.match(await draft.innerText(), /我的草稿 \(1\)/);
    await capture(p, 'ui-library-draft');
    for (const width of [320, 390, 621, viewport.width]) {
      await p.setViewportSize({width, height:viewport.height});
      const [a,b] = await Promise.all([draft.boundingBox(), saved.boundingBox()]);
      assert(a.x + a.width <= b.x && Math.abs(a.y - b.y) < 1, 'Draft should sit left of Favorites at ' + width);
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (width === 390) await capture(p, 'ui-library-draft-mobile');
    }

    await sodium.locator('[data-draft-op=lock]').click();
    await sodium.locator('[data-draft-op=unlock]').waitFor();
    await p.reload();
    await sodium.locator('[data-draft-op=unlock]').waitFor();
    assert(await sodium.locator('[data-draft-op=remove]').isDisabled());
    await sodium.locator('[data-draft-op=unlock]').click();
    await sodium.locator('[data-draft-op=lock]').waitFor();
    await sodium.locator('h3').click();
    await p.click('#mp-back');
    await sodium.waitFor();
    assert.equal(await draft.getAttribute('aria-current'), 'page');
    await sodium.locator('[data-bm]').click();
    await sodium.locator('.btn-saved').waitFor();
    await saved.click();
    await p.waitForSelector('[data-quick-add=sodium]:disabled');
    await p.click('[data-unbm=sodium]');
    await p.waitForSelector('#resource-grid .empty');
    await draft.click();
    await sodium.locator('[data-draft-op=remove]').click();
    await p.waitForSelector('.draft-empty');
    await p.click('[data-draft-op=undo]');
    await sodium.waitFor();

    await p.click('[data-lib-tab=discover]');
    await p.click('[data-quick-add=xaeros-minimap]');
    await draft.filter({hasText:'(2)'}).waitFor();
    await draft.click();
    await p.waitForSelector('.draft-resource[data-preview=xaeros-minimap]');
    assert.equal(await fabric.count(),0);
    assert.equal(await p.locator('.draft-resource').count(), 2);
    await p.click('#draft-workbench');
    const remove = p.locator('[data-op=remove][data-k=xaeros-minimap]');
    assert.equal(await p.locator('#pack-talk,#content #adjust').count(),0);
    await p.click('#orb-open');
    const question = await p.waitForSelector('#adjust textarea');
    await p.waitForSelector('#bc-setup');
    assert(await p.isVisible('#bc-setup'));
    assert.ok(await p.isVisible('#my-model-settings'));
    assert.match(await p.innerText('#adjust button[type=submit]'),/配置模型/);
    assert(await p.isEnabled('#adjust button[type=submit]'));
    await question.fill('第一行');
    await question.press('Shift+Enter');
    assert.equal(await question.inputValue(),'第一行\n');
    await question.press('Escape');
    assert.equal(await p.getAttribute('#orb-open','aria-expanded'),'false');
    await p.click('#orb-open');
    await question.fill('稍后继续编辑');
    await remove.click();
    await remove.waitFor({state:'detached'});
    assert(await question.evaluate(el=>el.isConnected));
    assert.equal(await question.inputValue(),'稍后继续编辑');
    await p.click('#orb-hide');
    console.log('PASS library draft layout, preview, bookmarks, locks, undo, dependencies and workbench.');
  } finally {
    await p.unroute(search, offline);
    await p.setViewportSize(viewport);
  }
};
