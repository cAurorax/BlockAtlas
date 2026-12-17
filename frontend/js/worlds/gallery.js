import { item } from '../shared/items.js';
import { worldPresentation } from './presentation.js';

export function mountGallery(section, { esc, run, openPhotos, publish, deleteShots, onCount }) {
  const { button, link, empty, bytes, date } = worldPresentation(esc);
  let shots = [];
  let visible = [];
  let query = '';

  section.innerHTML = `<div class="wa-shot-tools" hidden>
    <label><input type="checkbox" data-select-all>全选当前结果</label>
    <output></output>
    ${button('delete-shots','删除所选','wa-danger')}
  </div><div class="wa-grid"></div>`;
  const grid = section.querySelector('.wa-grid');
  const bar = section.querySelector('.wa-shot-tools');
  const all = bar.querySelector('[data-select-all]');
  const batch = bar.querySelector('[data-action=delete-shots]');

  function shotCard(s) {
    return `<article class="wa-card wa-shot" data-shot="${esc(s.filename)}">
      <button class="wa-thumb" data-action="zoom" aria-label="查看大图 ${esc(s.filename)}"><img loading="lazy" src="${esc(s.url)}" alt="${esc(s.filename)}"></button>
      <h2><label title="${esc(s.filename)}"><input type="checkbox" data-select-shot aria-label="选择截图 ${esc(s.filename)}"><span>${esc(s.filename)}</span></label></h2>
      <small>${s.width} × ${s.height} · ${bytes(s.size_bytes)} · ${date(s.modified_at)}</small>
      <footer>${button('publish',item('draft',17)+'发到广场','wa-primary')}${link(s.url,'下载原图',s.filename)}${button('delete-shot','删除','wa-danger')}</footer></article>`;
  }

  function syncSelection() {
    const count = grid.querySelectorAll('[data-select-shot]:checked').length;
    bar.hidden = !visible.length;
    all.checked = count > 0 && count === visible.length;
    all.indeterminate = count > 0 && count < visible.length;
    bar.querySelector('output').textContent = `已选 ${count} 张`;
    batch.disabled = !count;
  }

  function render() {
    const key = query.trim().toLowerCase();
    visible = key ? shots.filter(s => s.filename.toLowerCase().includes(key)) : shots;
    grid.innerHTML = visible.map(shotCard).join('') ||
      empty(key ? '没有匹配的截图。' : '还没有截图。在游戏里按 F2 截图。');
    syncSelection();
  }

  async function removeSelected(selected) {
    if (!selected.length) return;
    section.inert = true;
    try {
      const removed = new Set(await deleteShots(selected));
      if (!section.isConnected || !removed.size) return;
      // Keep the surviving nodes, including checked items that failed deletion.
      shots = shots.filter(s => !removed.has(s.filename));
      visible = visible.filter(s => !removed.has(s.filename));
      for (const card of grid.querySelectorAll('[data-shot]')) {
        if (removed.has(card.dataset.shot)) card.remove();
      }
      if (!visible.length) render();
      onCount(shots.length);
    } finally {
      section.inert = false;
    }
  }

  section.onchange = event => {
    if (event.target === all) {
      for (const box of grid.querySelectorAll('[data-select-shot]')) box.checked = all.checked;
    }
    syncSelection();
  };
  section.onclick = event => {
    const control = event.target.closest('[data-action]');
    if (!control) return;
    const action = control.dataset.action;
    if (action === 'delete-shots') {
      const checked = new Set([...grid.querySelectorAll('[data-select-shot]:checked')]
        .map(box => box.closest('[data-shot]').dataset.shot));
      const selected = visible.filter(s => checked.has(s.filename));
      return run(control, () => removeSelected(selected)).finally(syncSelection);
    }
    const filename = control.closest('[data-shot]')?.dataset.shot;
    const index = visible.findIndex(s => s.filename === filename);
    if (index < 0) return;
    if (action === 'delete-shot') {
      return run(control, () => removeSelected([visible[index]])).finally(syncSelection);
    }
    if (action === 'zoom') openPhotos(visible.map(({url, filename}) => ({url, filename})), index);
    if (action === 'publish') run(control, () => publish(visible[index]));
  };

  return {
    get query() { return query; },
    setShots(items) { shots = items; render(); },
    search(text) { query = text; render(); },
  };
}
