import { item } from '../shared/items.js';

const categories = [
  ['icon', 'Mod 与光影图标', 'mod'],
  ['preview', '预览图片', 'shot'],
  ['project', '资源介绍', 'book'],
  ['search', '搜索结果', 'vision'],
  ['versions', '版本与依赖', 'link'],
  ['manifest', 'Fabric 依赖清单', 'link'],
];

function size(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / 1048576).toFixed(1) + ' MB';
}

export function cacheSettings() {
  return `<section class="panel settings-card cache-card" data-pref="cache" hidden>
    <div class="settings-card-head">
      <h3>资源库缓存</h3>
      <button class="small ghost" type="button" id="cache-refresh">刷新统计</button>
    </div>
    <div class="cache-summary">
      <b id="cache-usage" aria-live="polite">正在统计…</b>
      <progress id="cache-meter" aria-label="缓存占用" value="0" max="100"></progress>
      <small id="cache-hits"></small>
    </div>
    <ul id="cache-categories"></ul>
    <form id="cache-settings">
      <label for="cache-limit">容量上限（MB）</label>
      <div class="cache-actions">
        <input id="cache-limit" type="number" min="1" max="4096" step="1" required disabled>
        <button type="submit" disabled>应用上限</button>
        <button type="button" class="ghost" id="cache-clear" disabled>清理缓存</button>
      </div>
      <small>本机共享，支持 1–4096 MB。超出上限时优先清理最久未使用的资源。</small>
      <small>清理会移除以上缓存，保留收藏、草稿、方案和游戏文件。</small>
      <p class="cache-message" role="status"></p>
    </form>
  </section>`;
}

export function bindCacheSettings(root, api, toast) {
  const el = selector => root.querySelector(selector);
  const form = el('#cache-settings');
  const limit = el('#cache-limit');
  const message = el('.cache-message');
  const refresh = el('#cache-refresh');
  const controls = [...form.elements];
  let busy = false;
  let writable = false;

  function render(stats) {
    const {used_bytes, limit_mb, memory_hits, disk_hits, misses, groups, can_manage} = stats;
    writable = can_manage;
    limit.value = limit_mb;
    el('#cache-usage').textContent = `已用 ${size(used_bytes)} / ${limit_mb} MB`;
    el('#cache-meter').value = 100 * used_bytes / (limit_mb * 1048576);
    el('#cache-hits').textContent = `本次运行　内存命中 ${memory_hits}　磁盘命中 ${disk_hits}　未命中 ${misses}`;
    el('#cache-categories').innerHTML = categories.map(([key, label, icon]) => {
      const row = groups[key] || {count: 0, bytes: 0};
      return `<li>${item(icon, 20)}<span>${label}</span><small>${row.count} 项</small><b>${size(row.bytes)}</b></li>`;
    }).join('');
    message.textContent = writable ? '' : '请在运行工坊的电脑上管理缓存。';
  }

  async function update(method = 'GET') {
    if (busy || !root.isConnected) return;
    busy = true;
    const body = method === 'PUT' ? {limit_mb: Number(limit.value)} : undefined;
    controls.forEach(control => control.disabled = true);
    refresh.disabled = true;
    try {
      const stats = await api('/resource-cache', {method, body});
      if (!root.isConnected) return;
      render(stats);
      if (method !== 'GET') toast(method === 'PUT' ? '已更新缓存上限' : '已清理资源库缓存');
    } catch (error) {
      message.textContent = error.message;
      el('#cache-usage').textContent = '统计暂不可用，请刷新重试';
    } finally {
      controls.forEach(control => control.disabled = !writable);
      refresh.disabled = false;
      busy = false;
    }
  }

  form.onsubmit = event => { event.preventDefault(); update('PUT'); };
  el('#cache-clear').onclick = () => update('DELETE');
  refresh.onclick = () => update();
  return () => update();
}
