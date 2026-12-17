const assert = require('node:assert/strict');
const {launchBrowser} = require('../runtime.cjs');
const url = process.env.SOCIAL_TEST_URL;

async function run(p) {
  const errors = [];
  p.on('pageerror', error => errors.push(error.message));
  p.setDefaultTimeout(10000);
  const go = name => p.goto(url + '/#' + name);
  const api = async path => {
    const response = await p.request.get(url + '/api/' + path);
    assert.equal(response.status(), 200, path);
    return response.json();
  };
  const stats = () => api('resource-cache');
  const bad = '/api/resource-cache/image?url=https%3A%2F%2Fexample.org%2Fimage.png';
  assert.equal((await p.request.get(url + bad)).status(), 401);
  await p.goto(url);
  await p.fill('#username', 'alice');
  await p.fill('#password', 'Alice123!');
  await p.click('#login-form button');
  await p.waitForSelector('.journal');
  assert.equal((await p.request.get(url + bad)).status(), 422);
  assert.equal((await stats()).limit_mb, 300);
  const slug = 'test-library';
  const card = '[data-preview="test-library"]';
  const images = async selector => p.waitForFunction(sel => {
    const items = [...document.querySelectorAll(sel)];
    return items.length && items.every(el => el.complete && el.naturalWidth > 0);
  }, selector);
  async function measure() {
    const begin = performance.now();
    await go('library');
    await images(card + ' > img');
    const middle = performance.now();
    assert.equal(await p.getAttribute(card + ' > img', 'loading'), 'lazy');
    await p.click(card + ' .resource-open');
    await p.waitForSelector('.mp-shot.gallery img');
    await images('.mp-hero img, .mp-prose img, .mp-shot.gallery img');
    assert.equal(await p.getAttribute('.mp-prose img','loading'), 'lazy');
    await p.waitForSelector('#mp-add:enabled');
    return [Math.round(middle - begin), Math.round(performance.now() - middle)];
  }
  const cold = await measure();
  const first = await stats();
  assert.deepEqual(Object.keys(first.groups).sort(), ['icon', 'preview', 'project', 'search', 'versions']);
  // A fresh document also rules out reuse of already decoded gallery images.
  await p.goto('about:blank');
  await p.goto(url);
  await p.waitForSelector('.journal');
  const warm = await measure();
  const second = await stats();
  assert.equal(first.misses, second.misses);
  assert.ok(second.memory_hits - first.memory_hits >= 6, JSON.stringify({ first, second }));
  await p.click('[data-mp-save]');
  await p.waitForSelector('[data-mp-save][aria-pressed=true]');
  const draft = await api('pack');
  await go('settings');
  await p.click('[data-settings=cache]');
  await p.waitForSelector('#cache-limit:enabled');
  assert.equal(await p.inputValue('#cache-limit'), '300');
  await p.fill('#cache-limit', '24');
  await p.click('#cache-settings button[type=submit]');
  await p.waitForFunction(() => document.querySelector('#cache-usage').textContent.endsWith('/ 24 MB'));
  await p.reload();
  await p.click('[data-settings=cache]');
  await p.waitForSelector('#cache-limit:enabled');
  assert.equal(await p.inputValue('#cache-limit'), '24');
  await p.setViewportSize({width: 360, height: 790});
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await p.click('#cache-clear');
  await p.waitForFunction(() => document.querySelector('#cache-usage').textContent.includes('已用 0 B /'));
  assert.equal((await stats()).used_bytes, 0);
  assert.ok((await api('bookmarks')).includes(slug));
  assert.deepEqual((await api('pack')).mods, draft.mods);
  assert.deepEqual(errors, []);
  console.log('PASS 180ms per mocked upstream request. Search with icon, project with images (ms):',
    'cold', cold, 'warm', warm, 'additional misses', second.misses - first.misses,
    'additional hits', second.memory_hits - first.memory_hits);
}
(async () => {
  const browser = await launchBrowser();
  try {
    await run(await browser.newPage({ viewport: {width: 1420, height: 950} }));
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
