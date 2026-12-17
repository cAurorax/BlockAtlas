// Called at the end of verify_ui, using its disposable seeded Alice draft.
const assert = require('node:assert/strict');

module.exports = async function conflictChecks(p, capture) {
  const url = new URL(p.url()).origin;
  const openLibrary = async () => {
    await p.click('.sidebar [data-view=library]');
    await p.waitForSelector('[data-quick-add=xaeros-minimap]');
    assert.equal(await p.locator('#conflict-map').count(), 0);
  };
  const openGraph = async () => {
    await p.click('#conflict-map');
    await p.waitForSelector('[data-graph-scope=draft][aria-pressed=true]');
    assert.equal(await p.locator('#send-conflict').count(), 0);
  };
  const slugs = () => p.locator('.conflict-svg .node').evaluateAll(nodes => nodes.map(n => n.dataset.slug).sort());
  const remove = async slug => {
    const button = p.locator('[data-op=remove][data-k="' + slug + '"]');
    await button.click();
    await button.waitFor({state:'detached'});
  };

  // Use the real local catalog fallback. No external search, graph or draft mocks.
  const offline = route => route.abort();
  const search = '**/api/library/search?*';
  await p.route(search, offline);
  try {
    await openLibrary();
    await p.click('.sidebar [data-view=bench]');
    await openGraph();
    assert.deepEqual(await slugs(), ['sodium']);
    await p.click('#close-modal');
    await remove('sodium');
    assert.equal(await p.locator('[data-k=fabric-api]').count(), 0);
    await openGraph();
    assert.deepEqual(await slugs(), []);
    assert.match(await p.innerText('.conflict-canvas'), /暂无 Mod/);
    await p.click('#close-modal');
    await openLibrary();
    await p.click('[data-quick-add=xaeros-minimap]');
    await p.waitForSelector('[data-quick-add=xaeros-minimap]:disabled');
    await p.click('.sidebar [data-view=bench]');
    await openGraph();
    assert.deepEqual(await slugs(), ['xaeros-minimap']);
    assert.equal(await p.locator('.edge-dep').count(), 0);
    assert.equal(await p.locator('.edge-bad').count(), 0);
    assert.match(await p.innerText('.issue-list'), /JourneyMap/);
    await capture(p, 'ui-conflicts-draft');

    await p.click('[data-graph-scope=catalog]');
    assert((await slugs()).includes('journeymap'));
    assert(!(await slugs()).includes('fabric-api'));
    await p.click('.node[data-slug=journeymap]');
    await p.click('[data-force=journeymap]');
    await p.waitForSelector('.edge-bad.hot', {state:'attached'});
    await capture(p, 'ui-conflicts-catalog');
    await p.click('#close-modal');
    await p.waitForSelector('[data-op=remove][data-k=journeymap]');
    assert.equal(await p.locator('[data-k=fabric-api]').count(), 0);

    await p.locator('.radar-stats button').filter({hasText:'1 组'}).click();
    await p.click('[data-keep=xaeros-minimap]');
    await p.waitForSelector('.node.bad', {state:'detached'});
    assert.deepEqual(await slugs(), ['xaeros-minimap']);
    await p.click('#close-modal');
    await p.locator('.radar-stats button').filter({hasText:'声明冲突'}).getByText('0 组').waitFor();
    assert.equal(await p.locator('[data-op=remove][data-k=journeymap]').count(), 0);
    await capture(p, 'ui-conflicts-repaired');

    // Another client changed the draft while this graph was open.
    await openGraph();
    assert((await p.request.post(url + '/api/pack/action', {data:{op:'undo',value:''}})).ok());
    await p.click('#refresh-conflicts');
    await p.waitForSelector('.edge-bad.hot', {state:'attached'});
    assert.deepEqual(await slugs(), ['journeymap','xaeros-minimap']);
    await p.click('#close-modal');
    await p.waitForSelector('[data-op=remove][data-k=journeymap]');
    await openLibrary();
    assert(await p.isDisabled('[data-quick-add=journeymap]'));
    assert.equal(await p.locator('[data-quick-add=fabric-api]').count(), 0);

    await p.click('[data-preview=journeymap] h3');
    await p.waitForSelector('#mp-add:disabled');
    await p.click('#mp-conflicts');
    await p.click('[data-keep=xaeros-minimap]');
    await p.waitForSelector('.node.bad', {state:'detached'});
    await p.click('#close-modal');
    await p.waitForSelector('#mp-add:enabled');
    // Preview an unselected project without forcing it back into the draft.
    await p.click('#mp-conflicts');
    await p.waitForSelector('[data-graph-scope=resource][aria-pressed=true]');
    assert.match(await p.innerText('.resource-compare'), /JourneyMap.*Xaero.*冲突/);
    assert.equal(await p.locator('.resource-focus').getAttribute('data-slug'), 'journeymap');
    assert.equal(await p.locator('.edge-bad.hot').count(), 1);
    await p.click('[data-graph-scope=draft]');
    assert.deepEqual(await slugs(), ['xaeros-minimap']);
    await p.click('[data-graph-scope=resource]');
    await p.click('#refresh-conflicts');
    await p.waitForSelector('#refresh-conflicts:enabled');
    assert.deepEqual(await slugs(), ['journeymap', 'xaeros-minimap']);
    assert.deepEqual((await (await p.request.get(url + '/api/pack')).json()).mods, ['xaeros-minimap']);
    await p.click('#close-modal');
  } finally {
    await p.unroute(search, offline);
  }
  console.log('PASS draft graph, empty state, full catalog, force, repair, refresh and host synchronization.');
};
