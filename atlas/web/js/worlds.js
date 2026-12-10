const modes = ['生存', '创造', '冒险', '旁观'];
const levels = ['和平', '简单', '普通', '困难'];
const encoded = encodeURIComponent;
const date = ms => ms ? new Date(ms).toLocaleString('zh-CN', {hour12:false}) : '未知';
function bytes(size) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  let i = 0;
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++; }
  return `${Number(size.toFixed(1))} ${units[i]}`;
}

export async function worldsView({api, esc, openModal, toast, navigate}) {
  const root = document.createElement('section');
  root.className = 'worlds-view';
  document.querySelector('#content').replaceChildren(root);
  const modal = document.querySelector('#modal');
  let tab = 'worlds', query = '', worlds = [], shots = [], stats, generation = 0;
  const post = (url, body) => api(url, {method:'POST', body});
  const remove = url => api(url, {method:'DELETE'});
  const worldUrl = w => `/worlds/${encoded(w.id)}`;
  const shotUrl = s => `/worlds/screenshots/${encoded(s.filename)}`;
  const button = (action, text, style = '') =>
    `<button type="button" class="wa-btn ${style}" data-action="${action}">${text}</button>`;
  const link = (url, text, name) =>
    `<a class="wa-btn" href="${esc(url)}" download="${esc(name)}">${text}</a>`;
  const tag = text => `<span class="wa-tag">${esc(text)}</span>`;
  const empty = text => `<p class="wa-empty">${text}</p>`;

  async function run(control, fn) {
    if (control.disabled) return;
    control.disabled = true;
    try { await fn(); } catch (error) { toast(error.message); }
    finally { control.disabled = false; }
  }
  function dialog(title, html) {
    openModal(title, `<div class="wa-dialog">${html}</div>`);
  }
  function submit(label, fn) {
    const form = modal.querySelector('form');
    const control = document.createElement('button');
    control.className = 'wa-btn wa-primary';
    control.textContent = label;
    form.append(control);
    form.onsubmit = event => {
      event.preventDefault();
      run(control, () => fn(new FormData(form)));
    };
  }
  function worldCard(w) {
    const url = worldUrl(w);
    const thumb = w.has_icon ? `<img width="64" height="64" src="/api${esc(url)}/icon" alt="">` : '<span aria-hidden="true">🌍</span>';
    return `<article class="wa-card" data-world="${esc(w.id)}">
      <header><div class="wa-icon">${thumb}</div><div><small>${esc(w.version ? 'Minecraft ' + w.version : 'Minecraft Java')}</small>
      <h2>${esc(w.name)}</h2><code>${esc(w.id)}</code></div></header>
      ${w.error ? `<p>${esc(w.error)}</p>` : `<div class="wa-row">${[modes[w.mode] || '未知模式', levels[w.difficulty] || '未知难度', ...(w.hardcore ? ['极限'] : []), ...(w.cheats ? ['允许作弊'] : [])].map(tag).join('')}</div>`}
      <div class="wa-seed"><span>种子</span><code>${esc(w.seed || '未知')}</code>${w.seed ? button('copy','复制') : ''}</div>
      <dl><div><dt>磁盘占用</dt><dd>${bytes(w.size_bytes)}</dd></div><div><dt>上次游玩</dt><dd>${date(w.last_played)}</dd></div></dl>
      <footer>${button('backup','🛡️ 备份快照','wa-primary')}${button('timeline',`🕰️ 快照与回滚 (${w.snapshots})`)}
      ${link('/api'+url+'/export','↓ 导出 .zip',w.id+'.zip')}${button('delete-world','删除','wa-danger')}</footer></article>`;
  }
  function shotCard(s) {
    return `<article class="wa-card wa-shot" data-shot="${esc(s.filename)}">
      <button class="wa-thumb" data-action="zoom" aria-label="查看大图 ${esc(s.filename)}"><img loading="lazy" src="${esc(s.url)}" alt="${esc(s.filename)}"></button>
      <h2>${esc(s.filename)}</h2><small>${s.width} × ${s.height} · ${bytes(s.size_bytes)} · ${date(s.modified_at)}</small>
      <footer>${button('publish','🚀 一键发到广场','wa-primary')}${link(s.url,'下载原图',s.filename)}${button('delete-shot','删除','wa-danger')}</footer></article>`;
  }
  function cards() {
    const grid = root.querySelector('.wa-grid');
    if (tab === 'shots') {
      grid.innerHTML = shots.map(shotCard).join('') || empty('暂时没有截图。在游戏中按 F2 截图，或生成演示场景。');
      return;
    }
    const key = query.trim().toLowerCase();
    const items = worlds.filter(w => [w.name,w.id,w.seed].some(x => String(x ?? '').toLowerCase().includes(key)));
    grid.innerHTML = items.map(worldCard).join('') || empty(key ? '没有匹配的存档。' : '存档目录为空。导入 .zip 或生成演示世界即可开始。');
  }
  function render() {
    root.innerHTML = `<header class="wa-heading"><h1>世界存档与实机画廊</h1><small>${esc(stats.saves_path)}</small></header>
      <div class="wa-stats">${[['世界存档数',stats.worlds],['安全快照数',stats.snapshots],['占用空间',bytes(stats.size_bytes)],['实机截图数',stats.screenshots]].map(([k,v])=>`<div><small>${k}</small><strong>${v}</strong></div>`).join('')}</div>
      <div class="wa-row">${button('demo','✨ 生成演示存档与截图','wa-primary')}${button('import','📦 导入 .zip 存档')}${button('refresh','↻ 刷新')}<input type="file" accept=".zip" hidden></div>
      <div class="wa-tools"><nav aria-label="存档与画廊">${button('worlds',`🌍 世界存档 (${worlds.length})`)}${button('shots',`📸 实机画廊 (${shots.length})`)}</nav>
      ${tab === 'worlds' ? `<input type="search" aria-label="搜索存档" placeholder="搜索世界名、目录名或种子" value="${esc(query)}">` : ''}</div><div class="wa-grid"></div>`;
    root.querySelector(`[data-action="${tab}"]`).setAttribute('aria-pressed','true');
    cards();
  }
  async function refresh() {
    const version = ++generation;
    const [list, gallery] = await Promise.all([api('/worlds'),api('/worlds/screenshots')]);
    if (!root.isConnected || version !== generation) return;
    worlds = list.worlds; stats = list.stats; shots = gallery;
    render();
  }
  async function timeline(w) {
    const url = worldUrl(w) + '/snapshots';
    const entries = await api(url);
    if (!root.isConnected) return;
    dialog(w.name + ' · 快照与回滚', entries.map(s => `<section class="wa-entry" data-snap="${s.id}">
      <strong>${date(s.created_at)}</strong> ${tag(s.kind === 'auto_pre_restore' ? '回滚前自动保护' : '手动快照')}
      <p>${esc(s.note || '无备注')}</p><div class="wa-row">${s.mods.map(tag).join('') || '未附带 Mod'}</div>
      <footer>${button('restore','一键回滚')}${link('/api'+url+'/'+s.id+'/download','下载 .zip',w.id+'-'+s.id+'.zip')}${button('discard','删除','wa-danger')}</footer></section>`).join('') || empty('尚无快照。可先为当前世界备份。'));
    modal.querySelector('.wa-dialog').onclick = event => {
      const control = event.target.closest('[data-action]');
      if (!control) return;
      const base = url + '/' + control.closest('[data-snap]').dataset.snap;
      const restore = control.dataset.action === 'restore';
      if (!confirm(restore ? '请先退出该世界。将创建当前进度的保护快照，再回滚到所选快照。继续？' : '永久删除这个快照？')) return;
      run(control, async () => {
        if (restore) await post(base+'/restore'); else await remove(base);
        toast(restore ? '世界已回滚，当前进度已备份' : '快照已删除');
        await refresh();
        if (modal.open && control.isConnected) await timeline(w);
      });
    };
  }
  function publish(s) {
    let media;
    dialog('发布到玩家广场', `<form><img class="wa-preview" src="${esc(s.url)}" alt="${esc(s.filename)}">
      <label>动态文字<textarea name="content" maxlength="3000">分享我的 Minecraft 世界。</textarea></label>
      <label>标签<input name="tags" value="实机截图" placeholder="用逗号分隔，最多 5 个"></label>
      <label>可见性<select name="visibility"><option value="public">公开</option><option value="friends">好友可见</option><option value="private">仅自己</option></select></label>
      <label><input type="checkbox" name="pack"> 附带当前整合包草稿</label></form>`);
    submit('发布动态', async f => {
      const tags = f.get('tags').split(/[,，]/).map(t => t.trim().replace(/^#+/, '')).filter(Boolean);
      if (tags.length > 5 || tags.some(t=>[...t].length > 20)) throw Error('最多 5 个标签，每个标签限 20 个字');
      media ??= await post(shotUrl(s)+'/to-media');
      await post('/posts',{media_ids:[media.id],content:f.get('content'),visibility:f.get('visibility'),tags,attach_pack:f.has('pack')});
      toast('截图已发布');
      if (!root.isConnected) return;
      dialog('动态已发布',button('feed','前往玩家广场','wa-primary'));
      modal.querySelector('[data-action="feed"]').onclick = () => { modal.close(); navigate('feed'); };
    });
  }
  root.oninput = event => {
    if (event.target.type === 'search') { query = event.target.value; cards(); }
  };
  root.onchange = event => {
    if (event.target.type !== 'file') return;
    const file = event.target.files[0];
    if (!file) return;
    const form = new FormData();
    form.append('file',file);
    run(root.querySelector('[data-action="import"]'),async () => {
      await post('/worlds/import',form); tab = 'worlds'; query = ''; toast('存档已导入'); await refresh();
    });
    event.target.value = '';
  };
  root.onclick = event => {
    const control = event.target.closest('[data-action]');
    if (!control) return;
    const action = control.dataset.action;
    const w = worlds.find(row => row.id === control.closest('[data-world]')?.dataset.world);
    const s = shots.find(row => row.filename === control.closest('[data-shot]')?.dataset.shot);
    run(control, async () => {
      switch (action) {
        case 'worlds': case 'shots': tab = action; render(); break;
        case 'refresh': await refresh(); break;
        case 'demo': await post('/worlds/demo'); await refresh(); toast('演示存档与截图已就绪'); break;
        case 'import': root.querySelector('[type=file]').click(); break;
        case 'copy': await navigator.clipboard.writeText(w.seed); toast('种子已复制'); break;
        case 'timeline': await timeline(w); break;
        case 'backup':
          dialog('备份 · '+w.name,'<form><label>备注（可选）<textarea name="note" maxlength="500" placeholder="记录这次备份的进度"></textarea></label></form>');
          submit('创建快照',async f => {
            await post(worldUrl(w)+'/snapshots',{note:f.get('note')}); modal.close(); toast('快照已保存'); await refresh();
          }); break;
        case 'zoom': dialog(s.filename,`<img class="wa-lightbox" src="${esc(s.url)}" alt="${esc(s.filename)}">`); break;
        case 'publish': publish(s); break;
        case 'delete-shot': case 'delete-world':
          if (!confirm(s ? '永久删除截图「'+s.filename+'」？' : '请先退出游戏。永久删除存档「'+w.name+'」？已有快照将保留。')) return;
          await remove(s ? shotUrl(s) : worldUrl(w)); toast('已删除'); await refresh(); break;
      }
    });
  };
  await refresh();
}
