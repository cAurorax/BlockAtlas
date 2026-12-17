// Link the real ES modules without evaluating UI code or requiring a live browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { SourceTextModule } = require('node:vm');

const web = path.resolve(__dirname, '../../../frontend');
const read = name => fs.readFileSync(path.join(web, name), 'utf8');
const files = new Set(fs.readdirSync(web, { recursive: true, withFileTypes: true })
  .filter(entry => entry.isFile())
  .map(entry => path.relative(web, path.join(entry.parentPath ?? entry.path, entry.name)).split(path.sep).join('/')));
const scripts = new Map();
const entries = new Set();
const styles = new Set();
const edges = new Map();

for (const file of files) {
  if (file.endsWith('.html')) {
    for (const [, asset] of read(file).matchAll(/(?:href|src)=["']\/static\/([^"'?#]+)/g)) {
      assert(files.has(asset), file + ' references missing asset ' + asset);
      if (asset.endsWith('.js')) entries.add(asset);
      if (asset.endsWith('.css')) styles.add(asset);
    }
  } else if (file.endsWith('.js')) {
    const mod = new SourceTextModule(read(file), { identifier: file });
    scripts.set(file, mod);
  }
}
assert(entries.size > 0, 'No script entrypoints');
for (const dir of ['js', 'css']) {
  for (const entry of fs.readdirSync(path.join(web, dir), { withFileTypes: true })) {
    if (entry.isDirectory()) continue;
    const name = dir + '/' + entry.name;
    assert(dir === 'js' && entries.has(name), 'Move non-entry file into a domain directory: ' + name);
  }
}
for (const name of files) {
  if (!name.endsWith('.css')) continue;
  assert(styles.has(name), 'Unreferenced stylesheet ' + name);
  const css = read(name).replace(/\/\*[\s\S]*?\*\//g, '');
  for (const [, ref] of css.matchAll(/\burl\(\s*["']?(\/static\/[^"'?#)\s]+)/gi)) {
    const asset = decodeURIComponent(ref.slice('/static/'.length));
    assert(files.has(asset), name + ' references missing asset ' + asset);
  }
}

function resolve(ref, name) {
  assert(ref.startsWith('./') || ref.startsWith('../'), name + ' uses a nonrelative import ' + ref);
  const target = path.posix.join(path.posix.dirname(name), ref);
  assert(scripts.has(target), name + ' imports missing module ' + target);
  if (name.startsWith('js/shared/')) {
    assert(target.startsWith('js/shared/'), name + ' imports a feature module ' + target);
  }
  return target;
}

for (const [name, mod] of scripts) {
  const dynamic = Array.from(read(name).matchAll(/\bimport\(\s*['"]([^'"]+)['"]\s*\)/g), match => match[1]);
  edges.set(name, new Set([...mod.dependencySpecifiers, ...dynamic].map(ref => resolve(ref, name))));
}
const visited = new Set();
function walk(name, stack = []) {
  assert(!stack.includes(name), 'Cycle ' + [...stack, name].join(' -> '));
  if (visited.has(name)) return;
  visited.add(name);
  for (const target of edges.get(name)) walk(target, [...stack, name]);
}
for (const name of entries) walk(name);
assert.deepEqual([...scripts.keys()].filter(name => !visited.has(name)), [], 'Unreferenced modules');

(async () => {
  for (const mod of scripts.values()) {
    if (mod.status === 'unlinked') {
      await mod.link((ref, parent) => scripts.get(resolve(ref, parent.identifier)));
    }
  }
  console.log('PASS', entries.size, 'entrypoints,', scripts.size, 'ES modules,', styles.size, 'stylesheets');
})().catch(error => { console.error(error); process.exitCode = 1; });
