import {item as sprite} from '../shared/items.js';
import {favoriteButton} from './library-items.js';

// The workbench owns the draft. Show its selected versions, even when the
// resource catalog now lists a newer release or no longer contains a project.
export function renderLibraryDraft({grid, banner, pack, catalog, saved, savedShaders, esc, asset, navigate, change}) {
  const {mods = [], locks = [], pins = {}, shaders = [], shader_pins: shaderPins = {}} = pack;
  const resources = new Map(catalog.map(item => [item.slug, item]));
  const rows = mods.map(slug => ({...resources.get(slug), ...pins[slug], slug}));
  const locked = new Set(locks);
  const total = mods.length + shaders.length;

  banner.innerHTML = `<span><b>${mods.length}</b> 个 Mod · <b>${shaders.length}</b> 个光影包</span>
    <span class="draft-actions">
      <button type="button" class="small ghost" data-draft-op="undo" ${pack.history?.length ? '' : 'disabled'}>撤销上一轮</button>
      <button type="button" class="small" id="draft-workbench">打开工作台</button>
    </span>`;
  banner.querySelector('#draft-workbench').onclick = () => navigate('bench');

  function card(item, key, shader) {
    const title = esc(item.title || item.name || key);
    const icon = asset(shader ? item.thumbnail_url : item.icon);
    const url = shader ? item.source_url : item.source;
    const source = /^https:\/\//.test(url || '') ? `<a href="${esc(url)}" target="_blank" rel="noopener">来源 ↗</a>` : '';
    const id = shader ? item.project_id : key;
    const favorite = (shader ? savedShaders : saved).has(id);
    const isLocked = !shader && locked.has(key);
    const preview=!shader&&item.title?`data-preview="${esc(key)}"`:'';
    const badge=shader?'光影包':'Mod';
    const description = esc(item.description || (item.title || item.name ? '' : '暂时无法读取该资源的详细信息'));
    const bookmark = id && (shader || resources.has(key))
      ? favoriteButton(id,favorite,shader?'data-shader-bookmark':'data-bm',esc) : '';
    return `<article class="resource draft-resource" data-kind="${shader?'shader':'mod'}" ${preview} data-resource-version="${esc(item.version||'')}">
      <span class="draft-icon" data-icon="${icon}" aria-hidden="true">${sprite(shader?'shaders':'mod',38)}</span>
      <small class="res-meta"><span class="badge-online">${badge}</span> · ${esc(item.version || '版本未知')}${isLocked ? ' · 已锁定' : ''}</small>
      <h3>${preview?`<a class="resource-open" href="#mod/${encodeURIComponent(key)}">${title}</a>`:title}</h3>
      <p title="${description}">${description}</p>
      <div>${source}${bookmark}
        ${shader ? '' : `<button type="button" class="small ghost" data-draft-op="${isLocked ? 'unlock' : 'lock'}" data-key="${esc(key)}">${isLocked ? '解锁' : '锁定'}</button>`}
        <button type="button" class="small ghost" data-draft-op="${shader ? 'remove-shader' : 'remove'}"
          data-key="${esc(key)}" ${isLocked ? 'disabled title="请先解锁"' : ''}>移出草稿</button>
      </div>
    </article>`;
  }

  grid.innerHTML = total
    ? rows.map(item => card(item, item.slug, false)).join('') +
      shaders.map(key => card(shaderPins[key] || {}, key, true)).join('')
    : '<div class="empty draft-empty">草稿里还没有资源。<br>在 Mod 或光影包下选择“加入草稿”。</div>';

  // Keep the type icon visible while a remote thumbnail loads or is unavailable.
  for (const placeholder of grid.querySelectorAll('.draft-icon')) {
    if (!placeholder.dataset.icon) continue;
    const image = new Image();
    image.alt = '';
    image.onload = () => placeholder.replaceWith(image);
    image.src = placeholder.dataset.icon;
  }
  for (const button of [...banner.querySelectorAll('[data-draft-op]'), ...grid.querySelectorAll('[data-draft-op]')]) {
    button.onclick = () => change(button.dataset.draftOp, button.dataset.key || '', shaders);
  }
  return rows;
}
