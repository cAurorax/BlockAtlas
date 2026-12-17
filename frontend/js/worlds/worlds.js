import {item} from '../shared/items.js';
import { mountGallery } from './gallery.js';
import { worldPresentation } from './presentation.js';
import {tagField,mountTags} from '../social/post-fields.js';
const modes = ['生存', '创造', '冒险', '旁观'];
const levels = ['和平', '简单', '普通', '困难'];
const encoded = encodeURIComponent;

export async function worldsView({api, esc, openModal, openPhotos, toast, navigate, defaultVisibility = 'public'}) {
  const root = document.createElement('section');
  root.className = 'worlds-view';
  document.querySelector('#content').replaceChildren(root);
  const {state}=await api('/launch/status');
  if(!root.isConnected)return;
  if(!state?.launchable){
    root.innerHTML=`<div class="page-head"><h1>${item('worlds',30)}世界存档</h1></div>
      <div class="empty" role="status"><p>请先安装游戏本体，再查看存档和截图。</p>
      <button type="button">${item('launch',20)}前往启动游戏</button></div>`;
    root.querySelector('button').onclick=()=>navigate('launch');
    toast('请先安装游戏本体。');
    return;
  }
  const modal = document.querySelector('#modal');
  let gallery;
  let tab = 'worlds', query = '', worlds = [], retained = [], stats, generation = 0;
  const post = (url, body) => api(url, {method:'POST', body});
  const remove = url => api(url, {method:'DELETE'});
  const worldUrl = w => `/worlds/${encoded(w.id)}`;
  const shotUrl = s => `/worlds/screenshots/${encoded(s.filename)}`;
  const { button, link, empty, bytes, date } = worldPresentation(esc);
  const tag = text => `<span class="wa-tag">${esc(text)}</span>`;


  async function run(control, fn) {
    if (control.disabled) return;
    control.disabled = true;
    try { await fn(); } catch (error) {
      const feedback = control.closest('.wa-dialog')?.querySelector('[role=alert]');
      if (modal.open && feedback?.isConnected) {
        feedback.textContent = error.message;
        feedback.scrollIntoView({block:'nearest'});
      } else toast(error.message);
    }
    finally { control.disabled = false; }
  }
  function dialog(title, html) {
    openModal(title, `<div class="wa-dialog">${html}<div role="alert"></div></div>`);
  }
  // Keep the timeline mounted underneath so cancelling a snapshot action
  // preserves the selected entry, scroll position and keyboard focus.
  function confirmWorldAction(title, target, detail, restore = false) {
    const prompt = document.createElement('dialog');
    prompt.className = 'wa-confirm';
    prompt.setAttribute('aria-labelledby','wa-confirm-title');
    prompt.setAttribute('aria-describedby','wa-confirm-target wa-confirm-detail');
    prompt.innerHTML = `<form method="dialog">
      <h2 id="wa-confirm-title">${item(restore?'backup':'notice',22)}${esc(title)}</h2>
      <strong id="wa-confirm-target">${esc(target)}</strong>
      <p id="wa-confirm-detail">${esc(detail)}</p>
      <footer>
        <button type="submit" class="ghost" value="cancel" autofocus>取消</button>
        <button type="submit" class="${restore?'wa-primary':'danger'}" value="confirm">${restore?'确认回滚':'确认删除'}</button>
      </footer></form>`;
    document.body.append(prompt);
    return new Promise(resolve=>{
      prompt.onclose = () => {
        prompt.remove();
        resolve(prompt.returnValue==='confirm' && root.isConnected);
      };
      prompt.showModal();
    });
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
    const thumb = w.has_icon ? `<img width="64" height="64" src="/api${esc(url)}/icon" alt="">` : item('worlds',44);
    return `<article class="wa-card" data-world="${esc(w.id)}">
      <header><div class="wa-icon">${thumb}</div><div><small>${esc(w.version ? 'Minecraft ' + w.version : 'Minecraft Java')}</small>
      <h2>${esc(w.name)}</h2><code>${esc(w.id)}</code></div></header>
      ${w.error ? `<p>${esc(w.error)}</p>` : `<div class="wa-row">${[modes[w.mode] || '未知模式', levels[w.difficulty] || '未知难度', ...(w.hardcore ? ['极限'] : []), ...(w.cheats ? ['允许作弊'] : [])].map(tag).join('')}</div>`}
      <div class="wa-seed"><span>种子</span><code>${esc(w.seed || '未知')}</code>${w.seed ? button('copy','复制') : ''}</div>
      <dl><div><dt>磁盘占用</dt><dd>${bytes(w.size_bytes)}</dd></div><div><dt>上次游玩</dt><dd>${date(w.last_played)}</dd></div></dl>
      <footer>${button('backup',item('backup',17)+'备份快照','wa-primary')}${button('timeline',`${item('day',17)}快照与回滚 (${w.snapshots})`)}
      ${link('/api'+url+'/export','导出 .zip',w.id+'.zip')}${button('delete-world','删除','wa-danger')}</footer></article>`;
  }
  async function deleteShots(selected) {
    const title = selected.length === 1 ? '删除截图' : `删除 ${selected.length} 张截图`;
    if (!await confirmWorldAction(title, selected.map(s=>s.filename).join('\n'), '将永久删除以上截图，无法恢复。')) return [];
    const items = selected.map(({filename, size_bytes, modified_at})=>({filename, size_bytes, modified_at}));
    const {deleted, failed} = await post('/worlds/screenshots/delete', items);
    toast(`已删除 ${deleted.length} 张截图` + (failed.length ? `，${failed.length} 张未删除，请刷新后检查` : ''));
    return deleted;
  }
  function updateShotCount(count) {
    stats.screenshots = count;
    root.querySelector('[data-stat=shot]').textContent = count;
    root.querySelector('[data-action=shots] span[data-count]').textContent = count;
  }
  function renderWorldCards() {
    const grid = root.querySelector('[data-list=worlds]');
    const key = query.trim().toLowerCase();
    const items = worlds.filter(w => [w.name,w.id,w.seed].some(x => String(x ?? '').toLowerCase().includes(key)));
    const backups = retained.filter(w => w.id.toLowerCase().includes(key)).map(w =>
      `<article class="wa-card" data-retained="${esc(w.id)}"><h2>${esc(w.id)}</h2>
      <p>原存档已不在目录中。可下载保留的快照，再通过「导入 .zip 存档」恢复为独立存档。</p>
      <footer>${button('retained', `查看保留快照 (${w.snapshots})`)}</footer></article>`);
    grid.innerHTML = [...items.map(worldCard), ...backups].join('') || empty(key ? '没有匹配的存档。' : '存档目录为空。导入 .zip 或生成演示世界即可开始。');
  }
  function render(shots) {
    const metrics = [['存档',stats.worlds,'worlds'],['快照',stats.snapshots,'backup'],['占用空间',bytes(stats.size_bytes),'files'],['截图',stats.screenshots,'shot']];
    if (!root.firstElementChild) root.innerHTML = `<header class="wa-heading page-head">
      <div><h1>${item('worlds',30)}世界存档</h1></div>
      <div class="page-head-actions">
        ${button('refresh','刷新')}${button('demo','生成演示存档与截图')}
        ${button('import',item('files')+'导入 .zip 存档','wa-primary')}<input type="file" accept=".zip" hidden>
      </div></header>
      <div class="wa-path">
        <span>存档目录</span><code></code>
        ${button('open-saves',item('files',18)+'打开文件夹')}
      </div>
      <div class="wa-stats">${metrics.map(([k,,icon])=>`<div>${item(icon,24)}<small>${k}</small><strong data-stat="${icon}"></strong></div>`).join('')}</div>
      <div class="wa-tools"><nav class="friends-sections" aria-label="存档与画廊">${button('worlds','')}${button('shots','')}</nav>
      <input type="search" aria-label="搜索存档"></div>
      <div class="wa-grid" data-list="worlds"></div>
      <section data-list="shots" hidden></section>`;
    gallery ??= mountGallery(root.querySelector('[data-list=shots]'), {
      esc, run, openPhotos, publish, deleteShots, onCount: updateShotCount,
    });
    root.querySelector('.wa-path code').textContent = stats.saves_path;
    root.querySelectorAll('.wa-stats strong').forEach((el,i) => { el.textContent = metrics[i][1]; });
    root.querySelector('[data-action=worlds]').innerHTML = `${item('worlds')}世界存档 (${worlds.length})`;
    root.querySelector('[data-action=shots]').innerHTML = `${item('shot')}<span>截图画廊 (<span data-count>${shots.length}</span>)</span>`;
    renderWorldCards();
    gallery.setShots(shots);
    selectTab();
  }
  function selectTab() {
    // Reuse both grids. The gallery keeps its decoded thumbnails and both
    // search results survive switching without refetching or rebuilding cards.
    const tools = root.querySelector('.wa-tools');
    const space = window.scrollY > 0 ? Math.max(0, innerHeight - tools.getBoundingClientRect().bottom) : 0;
    for (const grid of root.querySelectorAll('[data-list]')) {
      grid.hidden = grid.dataset.list !== tab;
      if (!grid.hidden) grid.style.minHeight = space ? space+'px' : '';
    }
    root.querySelectorAll('.wa-tools button').forEach(el => el.setAttribute('aria-pressed',String(el.dataset.action === tab)));
    const search = root.querySelector('[type=search]');
    search.placeholder=tab==='worlds'?'搜索世界名、目录名或种子':'按文件名搜索截图';
    search.setAttribute('aria-label',tab==='worlds'?'搜索存档':'搜索截图');
    const text = tab === 'worlds' ? query : gallery.query;
    if (search.value!==text)search.value=text;
  }
  async function refresh() {
    const version = ++generation;
    const [list, shots] = await Promise.all([api('/worlds'),api('/worlds/screenshots')]);
    if (!root.isConnected || version !== generation) return;
    worlds = list.worlds; retained = list.retained || []; stats = list.stats;
    render(shots);
  }
  async function timeline(w, downloadOnly = false) {
    const url = worldUrl(w) + '/snapshots';
    const entries = await api(url);
    if (!root.isConnected) return;
    dialog(downloadOnly ? w.id + ' · 保留快照' : w.name + ' · 快照与回滚', entries.map(s => `<section class="wa-entry" data-snap="${s.id}">
      <strong>${date(s.created_at)}</strong> ${tag(s.kind === 'auto_pre_restore' ? '回滚前自动保护' : '手动快照')}
      <p>${esc(s.note || '无备注')}</p><div class="wa-row">${s.mods.map(tag).join('') || '未附带 Mod'}</div>
      <footer>${downloadOnly ? '' : button('restore','一键回滚')}${link('/api'+url+'/'+s.id+'/download','下载 .zip',w.id+'-'+s.id+'.zip')}${downloadOnly ? '' : button('discard','删除','wa-danger')}</footer></section>`).join('') || empty('尚无快照。可先为当前世界备份。'));
    if (downloadOnly) return;
    modal.querySelector('.wa-dialog').onclick = async event => {
      const control = event.target.closest('[data-action]');
      if (!control) return;
      const base = url + '/' + control.closest('[data-snap]').dataset.snap;
      const restore = control.dataset.action === 'restore';
      const entry = entries.find(s=>String(s.id)===control.closest('[data-snap]').dataset.snap);
      const approved = await confirmWorldAction(
        restore ? '回滚快照' : '删除快照',
        w.name+' · '+date(entry.created_at)+(entry.note?' · '+entry.note:''),
        restore ? '请先退出这个世界。回滚前会为当前进度创建保护快照。' : '删除后无法恢复此快照。当前世界的进度不受影响。',
        restore,
      );
      if (!approved || !modal.open || !control.isConnected) return;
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
      <label>标题<input name="title" maxlength="80" placeholder="写个标题（选填）"></label>
      <label>正文<textarea name="content" maxlength="3000">分享我的 Minecraft 世界。</textarea></label>
      ${tagField('shot-tags')}
      <label>可见性<select name="visibility"><option value="public">公开</option><option value="friends">好友可见</option><option value="private">仅自己</option></select></label>
      <label><input type="checkbox" name="pack"> 附带当前整合包草稿</label></form>`);
    modal.querySelector('[name=visibility]').value = defaultVisibility;
    const topics=mountTags(modal.querySelector('form'),['实机截图'],[],esc,toast);
    submit('发布动态', async f => {
      const tags = topics.commit();
      media ??= await post(shotUrl(s)+'/to-media');
      await post('/posts',{media_ids:[media.id],title:f.get('title').trim(),content:f.get('content'),visibility:f.get('visibility'),tags,attach_pack:f.has('pack')});
      toast('截图已发布');
      if (!root.isConnected) return;
      dialog('动态已发布',button('feed','前往玩家广场','wa-primary'));
      modal.querySelector('[data-action="feed"]').onclick = () => { modal.close(); navigate('feed'); };
    });
  }
  root.oninput = event => {
    if (event.target.type !== 'search') return;
    if (tab === 'shots') return gallery.search(event.target.value);
    query = event.target.value;
    renderWorldCards();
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
    if (!control || control.closest('[data-list=shots]')) return;
    const action = control.dataset.action;
    if (action === 'worlds' || action === 'shots') {
      if (tab !== action) { tab = action; selectTab(); }
      return;
    }
    const w = worlds.find(row => row.id === control.closest('[data-world]')?.dataset.world);
    run(control, async () => {
      switch (action) {
        case 'open-saves': await post('/launch/folders/saves'); break;
        case 'refresh': await refresh(); break;
        case 'demo': await post('/worlds/demo'); await refresh(); toast('演示存档与截图已就绪'); break;
        case 'import': root.querySelector('[type=file]').click(); break;
        case 'copy': await navigator.clipboard.writeText(w.seed); toast('种子已复制'); break;
        case 'timeline': await timeline(w); break;
        case 'retained': await timeline({id:control.closest('[data-retained]').dataset.retained}, true); break;
        case 'backup':
          dialog('备份 · '+w.name,'<form><label>备注（可选）<textarea name="note" maxlength="500" placeholder="记录这次备份的进度"></textarea></label></form>');
          submit('创建快照',async f => {
            await post(worldUrl(w)+'/snapshots',{note:f.get('note')}); modal.close(); toast('快照已保存'); await refresh();
          }); break;
        case 'delete-world':
          if (!await confirmWorldAction(
            '删除存档', w.name+' · '+w.id,
            '请先退出游戏。存档将被永久删除，已有快照会保留。',
          ) || !control.isConnected) return;
          await remove(worldUrl(w)); toast('已删除'); await refresh(); break;
      }
    });
  };
  await refresh();
}
