import { addWithDependencies, reviewVersions } from '../packs/dependency-plan.js';
import { item } from '../shared/items.js';
import { currentSearch, resultHeading, resourceTypes } from '../app/quick-search.js';
import { renderShaderLibrary, shaderCard } from './shader-library.js';
import { modCard, updateFavorite, personalFilters } from './library-items.js';
import { resourcePager, pageSize } from './resource-pager.js';
import { renderLibraryDraft } from './library-draft.js';

export const libraryPages = {
  discover: 'library',
  shaders: 'libraryShaders',
  draft: 'libraryDraft',
  saved: 'librarySaved',
};
const alias = {
  sodium: '性能优化',
  jei: '配方查询',
  appleskin: '食物信息',
  'fabric-api': '基础依赖',
  fallingtree: '连锁伐木',
};
let notesToken = 0;

export async function renderLibraryView(
  {
    $,
    state,
    api,
    esc,
    query,
    toast,
    head,
    openModal,
    navigate,
    landing,
    asset,
    fmtDownloads,
    removeShader,
    refreshVisiblePack,
    onPageChanged,
  },
  initialTab = 'discover',
) {
  async function resourceNotes(v, onBookmarkChange, expected = null) {
    const token = expected?.token ?? ++notesToken;
    const n = await api('/library/' + v.slug + '/notes');
    if (!host.isConnected || token !== notesToken) return;
    const dlg = document.querySelector('#modal');
    if (expected) {
      if (!dlg?.open || !expected.form.isConnected) return;
    } else if (dlg?.open) {
      return;
    }
    openModal(
      v.title + ' · 实测记录',
      `<p>Java 1.20.1 / Fabric · ${esc(v.version)}</p><button id="star" class="ghost">${item(n.saved ? 'filled' : 'saved')}${n.saved ? '取消收藏' : '收藏资源'}</button>${n.changed ? '<p>收藏的版本已经更新</p>' : ''}<div>${n.notes.map((x) => `<p><b>${esc(x.nickname)} · ${esc(x.result)}</b> <small>${esc(x.version)}</small><br>${esc(x.note)}</p>`).join('') || '<p class="hint">还没有玩家提交实测。运行成功与否由玩家记录，星级评分单独统计。</p>'}</div><form id="field"><select name="result"><option>成功</option><option>异常</option><option>未启动</option></select><input name="note" required maxlength="400" placeholder="写下运行环境和实际表现"><button>保存我的实测</button></form>`,
    );
    const form = $('#field');

    $('#star').onclick = async (e) => {
      const btn = e.currentTarget;
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        const res = await api('/library/' + v.slug + '/bookmark', { method: 'PUT' });
        onBookmarkChange?.(v.slug, res.saved);
        await resourceNotes(v, onBookmarkChange, { token, form });
      } catch (err) {
        toast(err.message);
      } finally {
        if (btn.isConnected) btn.disabled = false;
      }
    };
    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = e.target.querySelector('button');
      if (btn?.disabled) return;
      if (btn) btn.disabled = true;
      try {
        await api('/library/' + v.slug + '/notes', {
          method: 'POST',
          body: { version: v.version, ...Object.fromEntries(new FormData(e.target)) },
        });
        await resourceNotes(v, onBookmarkChange, { token, form });
      } catch (err) {
        toast(err.message);
      } finally {
        if (btn?.isConnected) btn.disabled = false;
      }
    };
  }

  const host = $('#content'),
    search = currentSearch();
  const [packData, bmList, shaderBookmarks] = await Promise.all([
    api('/pack'),
    api('/bookmarks'),
    api('/shaders/bookmarks'),
  ]);
  if (!host.isConnected) return;
  let draftMods,
    shaderCount,
    editingDraft = false;
  const shaderSelected = new Set();
  function readPack(pack) {
    draftMods = new Set(pack.mods || []);
    shaderCount = pack.shaders?.length || 0;
    shaderSelected.clear();
    for (const key of pack.shaders || []) {
      const id = pack.shader_pins?.[key]?.project_id;
      if (id) shaderSelected.add(id);
    }
  }
  readPack(packData);
  let savedSet = new Set(bmList || []),
    shaderSaved = new Map((shaderBookmarks || []).map((x) => [x.id, x]));
  const remembered = history.state?.libraryFilters;
  let activeTab = initialTab,
    activeCat = remembered?.category || '',
    currentQuery = search?.term || remembered?.query || '',
    reqSeq = 0,
    page = remembered?.page || 0;
  const categories = [
    ['', '热门', 'fire'],
    ['optimization', '性能优化', 'launch'],
    ['adventure', '探索地图', 'feed'],
    ['utility', '实用工具', 'mod'],
    ['decoration', '画质外观', 'shaders'],
  ];
  const renderMod = (x, local = false, collection = false) =>
    modCard(x, {
      esc,
      asset,
      fmtDownloads,
      alias,
      local,
      collection,
      draft: draftMods.has(x.slug),
      saved: savedSet.has(x.slug),
    });

  const results = `<div id="mod-area"><div id="online-banner" class="online-banner" role="status"></div><div id="resource-grid"></div></div>
  <div class="shader-pagination" id="mod-pagination"></div>`;
  if (search) {
    host.innerHTML =
      resultHeading(search, esc) +
      `<div class="quick-kind" role="group" aria-label="资源类型">
    <button class="ghost" type="button" data-results-kind="mod" aria-controls="results-mod">${item('mod')}Mod <small>…</small></button>
    <button class="ghost" type="button" data-results-kind="shader" aria-controls="shader-area">${item('shaders')}光影包 <small>…</small></button>
  </div><section id="results-mod">${results}</section><section id="shader-area" hidden></section>`;
  } else {
    host.innerHTML =
      head('资源库', 'Java 1.20.1 · Fabric') +
      `<div class="lib-tabs-row"><nav aria-label="资源分区" class="friends-sections">
    <button type="button" data-lib-tab="discover">${item('mod')}Mod</button>
    <button type="button" data-lib-tab="shaders">${item('shaders')}光影包</button>
    <button type="button" data-lib-tab="draft">${item('draft')}我的草稿</button>
    <button type="button" data-lib-tab="saved">${item('saved')}我的收藏</button>
  </nav></div>
  <div id="discover-controls"><form id="online-search-form" class="lib-toolbar">
    <input type="search" id="findmod" aria-label="搜索 Mod" maxlength="120" placeholder="搜索 Mod 名称或用途，例如小地图">
    <button type="submit" id="search-online">搜索</button>
    <button type="button" class="small ghost" id="reset-search" hidden>清除</button>
  </form>
  <div class="cat-pills">${categories.map(([k, label, icon]) => `<button type="button" data-cat="${k}" class="${k === '' ? 'active' : ''}">${item(icon, 18)}${label}</button>`).join('')}</div></div>
  <div class="lib-toolbar" id="personal-filter" hidden>
    <input type="search" aria-label="筛选我的资源" maxlength="120">
    <select aria-label="资源类型"><option value="">全部类型</option><option value="mod">Mod</option><option value="shader">光影包</option></select>
    <button type="button" class="small ghost" hidden>清除</button><output></output>
  </div>
  ${results}<div id="shader-area" hidden></div>`;
    $('#findmod').value = currentQuery;
  }
  const updateHits = search ? resourceTypes(host) : null;
  const filterPersonal = search ? null : personalFilters(host);
  const syncTabUI = () => {
    if (!host.isConnected || search) return;
    const savedTotal = savedSet.size + shaderSaved.size;
    $('[data-lib-tab="draft"]', host).innerHTML =
      `${item('draft')}我的草稿 (${draftMods.size + shaderCount})`;
    $('[data-lib-tab="saved"]', host).innerHTML =
      `${item(savedTotal ? 'filled' : 'saved')}我的收藏 (${savedTotal})`;
    filterPersonal(activeTab);
    host.querySelectorAll('[data-lib-tab]').forEach((btn) => {
      if (btn.dataset.libTab === activeTab) btn.setAttribute('aria-current', 'page');
      else btn.removeAttribute('aria-current');
    });
    $('#discover-controls').hidden = activeTab !== 'discover';
    $('#mod-pagination').hidden = activeTab !== 'discover';
    $('#mod-area').hidden = activeTab === 'shaders';
    $('#shader-area').hidden = activeTab !== 'shaders';
  };
  const syncDraftButtons = () => {
    if (!host.isConnected) return;
    syncTabUI();
    host.querySelectorAll('[data-quick-add]').forEach((b) => {
      const inDraft = draftMods.has(b.dataset.quickAdd);
      b.disabled = inDraft || b.hasAttribute("data-unavailable");
      b.textContent = inDraft ? '已在草稿' : '加入草稿';
    });
  };
  host.refreshPack = async () => {
    if (activeTab === 'draft' || activeTab === 'saved') return loadPersonal();
    const snapshot = await api('/pack');
    if (!host.isConnected) return;
    readPack(snapshot);
    syncDraftButtons();
    host.querySelectorAll('[data-shader-add]').forEach((button) => {
      button.disabled = shaderSelected.has(button.dataset.shaderAdd);
      button.textContent = button.disabled ? '已在草稿' : '加入草稿';
    });
  };
  const bindQuickAdd = () => {
    document.querySelectorAll('[data-quick-add]').forEach(
      (b) =>
        (b.onclick = async () => {
          const slug = b.dataset.quickAdd,
            orig = b.textContent,
            owner = state.user.id;
          b.disabled = true;
          b.textContent = '解析依赖中…';
          try {
            const out = await addWithDependencies(slug);
            if (!out) { b.disabled = false; b.textContent = orig; return; }
            if (state.user?.id !== owner) return;
            if (!host.isConnected) {
              // Resolution can outlast navigation to the workbench. Update only
              // the currently mounted pack controls, keeping the user's filter.
              await refreshVisiblePack();
            } else {
              readPack(out);
              syncDraftButtons();
              if (activeTab === 'draft') await loadPersonal();
            }
            toast(
              out.auto_deps?.length
                ? `已加入 ${out.added}（自动补齐依赖：${out.auto_deps.join('、')}）`
                : out.last,
            );
          } catch (e) {
            b.disabled = false;
            b.textContent = orig;
            toast(e.message);
          }
        }),
    );
  };
  const bindPreview = (items = []) => {
    document.querySelectorAll('[data-preview]').forEach((card) => {
      const open = () => {
        const slug = card.dataset.preview;
        const item = items.find((x) => x.slug === slug);
        if (item) {
          try {
            sessionStorage.setItem('atlas-current-mod', JSON.stringify(item));
          } catch {}
        }
        const hash = '#mod/' + encodeURIComponent(slug);
        const libraryFilters = {
          query: currentQuery,
          category: activeCat,
          page,
          personal: $('#personal-filter input')?.value,
          type: $('#personal-filter select')?.value,
          slug,
          scroll: window.scrollY,
        };
        history.replaceState({ libraryFilters }, '', location.href);
        history.pushState({ libraryPage: libraryPages[activeTab], returnToLibrary: true }, '', hash);
        navigate(landing(), false);
      };
      card.addEventListener('click', (event) => {
        const selection = window.getSelection();
        if (
          (event.detail && !selection.isCollapsed && card.contains(selection.anchorNode)) ||
          event.target.closest('button,a:not(.resource-open)') ||
          event.ctrlKey ||
          event.metaKey ||
          event.shiftKey ||
          event.altKey
        )
          return;
        event.preventDefault();
        open();
      });
      card.addEventListener('keydown', (event) => {
        if (event.target !== card) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          open();
        }
      });
    });
  };

  // Only look up the specific online project just saved. Browsing a page of
  // search hits must not issue one release request per card.
  const checkBookmarkedVersion = async (card, entry) => {
    if (!card || !entry || entry.cached || entry.availability) return;
    const add = card.querySelector('[data-quick-add]');
    if (!add || add.disabled) return;
    add.disabled = true;
    const version = await api('/library/' + encodeURIComponent(entry.slug) + '/availability').catch(() => null);
    if (!card.isConnected) return;
    if (version) Object.assign(entry, version);
    if (entry.availability === 'preview' || entry.availability === 'incompatible') {
      add.dataset.unavailable = '';
      card.querySelector('.res-meta').textContent = entry.availability === 'preview' ? '仅预览版' : '暂无兼容版';
    }
    add.disabled = draftMods.has(entry.slug) || add.hasAttribute('data-unavailable');
  };
  const bindCloudBookmarks = (entries = []) => {
    document.querySelectorAll('[data-bm]').forEach(
      (b) =>
        (b.onclick = async () => {
          const slug = b.dataset.bm,
            was = savedSet.has(slug);
          b.disabled = true;
          b.textContent = '保存中…';
          try {
            const out = await api('/library/' + encodeURIComponent(slug) + '/bookmark', { method: 'PUT' });
            if (out.saved) savedSet.add(slug);
            else savedSet.delete(slug);
            updateFavorite(b, out.saved);
            if (out.saved) checkBookmarkedVersion(b.closest('[data-preview]'), entries.find(x => x.slug === slug));
            syncTabUI();
            toast(out.saved ? '已加入「我的收藏」' : '已取消收藏');
          } catch (e) {
            updateFavorite(b, was);
            toast(e.message);
          } finally {
            b.disabled = false;
          }
        }),
    );
  };

  const modPager = resourcePager($('#mod-pagination'), 'mod', $('#resource-grid'), (target) => {
    page = target - 1;
    return loadDiscover(currentQuery, activeCat);
  });
  let pendingSearch;
  const loadDiscover = async (q = '', cat = activeCat) => {
    // A new query may arrive while the initial hot list is still loading.
    // Ignore only a duplicate of the same in-flight page, not Enter on a new term.
    const requestKey = JSON.stringify([q.trim(), cat, page]);
    if (pendingSearch?.id === reqSeq && pendingSearch.key === requestKey) return;
    const mySeq = ++reqSeq;
    pendingSearch = { id: mySeq, key: requestKey };
    modPager.loading();
    currentQuery = q.trim();
    activeCat = cat;
    if (!search) $('#reset-search').hidden = !currentQuery;
    document
      .querySelectorAll('[data-cat]')
      .forEach((btn) => btn.classList.toggle('active', btn.dataset.cat === activeCat));
    const searchBtn = $('#search-online');
    searchBtn?.setAttribute('aria-busy', 'true');
    $('#online-banner').textContent = currentQuery ? `正在搜索“${currentQuery}”…` : '正在加载热门 Mod…';
    try {
      const res = await api(
        '/library/search?' +
          query({ q: currentQuery, category: activeCat, limit: pageSize, offset: page * pageSize }),
      );
      if (mySeq !== reqSeq || activeTab !== 'discover' || !host.isConnected) return;
      const total = Number(res.total_hits ?? res.items.length);
      updateHits?.('mod', total);
      modPager.update(page + 1, total);
      const tip = res.translated && res.translated !== res.query ? ` · ${esc(res.translated)}` : '';
      $('#online-banner').innerHTML = search
        ? ''
        : `<span>Modrinth · ${total.toLocaleString('zh-CN')} 个 Mod${tip}</span><small>加入草稿时会自动补齐依赖</small>`;
      if (search) $('#mod-pagination').hidden = total <= pageSize;
      $('#resource-grid').innerHTML =
        res.items.map((x) => renderMod(x)).join('') || '<div class="empty">没有找到匹配的 Mod。</div>';
      bindCloudBookmarks(res.items);
      bindQuickAdd();
      bindPreview(res.items);
    } catch (err) {
      if (mySeq !== reqSeq || activeTab !== 'discover' || !host.isConnected) return;
      try {
        modPager.update(1, null);
        const fallback = await api('/library');
        if (mySeq !== reqSeq || activeTab !== 'discover' || !host.isConnected) return;
        const rows = currentQuery
          ? fallback.filter((x) =>
              [x.title, x.slug, alias[x.slug], x.description]
                .join(' ')
                .toLowerCase()
                .includes(currentQuery.toLowerCase()),
            )
          : fallback;
        updateHits?.('mod', rows.length);
        if (search) $('#mod-pagination').hidden = true;
        $('#online-banner').innerHTML =
          `<span>Modrinth 暂时不可用，显示本地资源（${rows.length}）</span><button class="small ghost" type="button" id="retry-search">重试</button>`;
        $('#retry-search').onclick = () => loadDiscover(currentQuery, activeCat);
        $('#resource-grid').innerHTML =
          rows.map((x) => renderMod(x, true)).join('') || '<div class="empty">本地没有匹配的 Mod。</div>';
        bindCloudBookmarks();
        bindQuickAdd();
        bindPreview(rows);
      } catch {
        if (mySeq === reqSeq && activeTab === 'discover' && host.isConnected) {
          updateHits?.('mod', null);
          $('#online-banner').textContent = err.message;
          $('#resource-grid').innerHTML = '';
        }
      }
    } finally {
      if (pendingSearch?.id === mySeq) {
        pendingSearch = null;
        searchBtn?.removeAttribute('aria-busy');
      }
    }
  };

  const toggleShader = async (id, button) => {
    button.disabled = true;
    try {
      const out = await api('/shaders/bookmarks/' + encodeURIComponent(id), { method: 'PUT' });
      if (out.saved) shaderSaved.set(id, out.item);
      else shaderSaved.delete(id);
      syncTabUI();
      if (activeTab === 'saved') await loadPersonal();
      else {
        updateFavorite(button, out.saved);
      }
      toast(out.saved ? '光影已加入收藏' : '已取消收藏');
    } catch (e) {
      toast(e.message);
    } finally {
      button.disabled = false;
    }
  };
  const addShader = async (id, button) => {
    button.disabled = true;
    button.textContent = '解析前置中…';
    try {
      const out = await reviewVersions(await api('/pack/shaders', { method: 'POST', body: { project_id: id, preview_changes: true } }));
      if (!out) { button.disabled = false; button.textContent = '加入草稿'; return; }
      shaderSelected.add(id);
      shaderCount = out.shaders.length;
      draftMods = new Set(out.mods || draftMods);
      syncDraftButtons();
      if (activeTab === 'draft') await loadPersonal();
      button.textContent = '已在草稿';
      toast('光影已加入草稿，Iris 及所需前置已检查');
    } catch (e) {
      button.disabled = false;
      button.textContent = '加入草稿';
      toast(e.message);
    }
  };
  const loadShaders = () =>
    renderShaderLibrary({
      api,
      toast,
      term: search?.term,
      updateHits,
      container: $('#shader-area'),
      savedIds: shaderSaved,
      selectedIds: shaderSelected,
      onBookmark: toggleShader,
      onAdd: addShader,
    });
  const changeDraft = async (op, value, shaders) => {
    if (editingDraft) return;
    editingDraft = true;
    const buttons = host.querySelectorAll('[data-draft-op]:enabled');
    buttons.forEach((button) => {
      button.disabled = true;
    });
    try {
      if (op === 'remove-shader') {
        await removeShader(shaders, value);
      } else {
        await api('/pack/action', { method: 'POST', body: { op, value } });
      }
      if (!host.isConnected) return;
      if (activeTab === 'draft' || activeTab === 'saved') await loadPersonal();
      else {
        const pack = await api('/pack');
        readPack(pack);
        syncDraftButtons();
        host.querySelectorAll('[data-shader-add]').forEach((button) => {
          button.disabled = shaderSelected.has(button.dataset.shaderAdd);
          button.textContent = button.disabled ? '已在草稿' : '加入草稿';
        });
      }
      toast({ lock: '已锁定', unlock: '已解锁', undo: '已撤销上一轮' }[op] || '已移出草稿');
    } catch (error) {
      if (host.isConnected) {
        toast(error.message);
        if (activeTab === 'draft') await loadPersonal();
      }
    } finally {
      editingDraft = false;
      buttons.forEach((button) => {
        button.disabled = false;
      });
    }
  };
  const loadPersonal = async () => {
    if (!host.isConnected || !['draft', 'saved'].includes(activeTab)) return;
    const mySeq = ++reqSeq;
    const tab = activeTab,
      grid = $('#resource-grid'),
      banner = $('#online-banner');
    if (!grid.childElementCount) banner.textContent = tab === 'draft' ? '正在加载草稿…' : '正在加载收藏…';
    let data;
    try {
      const list = api(tab === 'saved' ? '/bookmarks?details=true' : '/library');
      const first = mySeq === 1 && tab === initialTab;
      data = await Promise.all([
        first ? bmList : tab === 'saved' ? [] : api('/bookmarks'),
        list,
        first ? packData : api('/pack'),
        first ? shaderBookmarks : api('/shaders/bookmarks'),
      ]);
    } catch (error) {
      if (mySeq !== reqSeq || !grid.isConnected || activeTab !== tab) return;
      grid.replaceChildren();
      banner.innerHTML = `<span>${esc(error.message)}</span><button type="button" class="small ghost">重新加载</button>`;
      banner.querySelector('button').onclick = loadPersonal;
      return;
    }
    if (mySeq !== reqSeq || !grid.isConnected || activeTab !== tab) return;
    const [ids, allItems, curPack, shaderItems] = data;
    savedSet = new Set(tab === 'saved' ? allItems.map(x => x.slug) : ids);
    shaderSaved = new Map((shaderItems || []).map((x) => [x.id, x]));
    readPack(curPack);
    syncTabUI();
    if (tab === 'draft') {
      const rows = renderLibraryDraft({
        grid,
        banner,
        pack: curPack,
        catalog: allItems,
        saved: savedSet,
        savedShaders: shaderSaved,
        esc,
        asset,
        navigate,
        change: changeDraft,
      });
      bindCloudBookmarks();
      grid
        .querySelectorAll('[data-shader-bookmark]')
        .forEach((b) => (b.onclick = () => toggleShader(b.dataset.shaderBookmark, b)));
      bindPreview(rows);
      filterPersonal(tab);
      return;
    }
    const rows = allItems;
    banner.textContent = `${rows.length} 个 Mod · ${shaderSaved.size} 个光影包`;
    grid.innerHTML =
      rows.map((x) => renderMod(x, !x.project_only, true)).join('') +
        [...shaderSaved.values()].map((x) => shaderCard(x, true, shaderSelected.has(x.id))).join('') ||
      '<div class="empty">还没有收藏。<button type="button" class="ghost small" id="browse-mods">浏览 Mod</button></div>';
    grid
      .querySelector('#browse-mods')
      ?.addEventListener('click', () => host.querySelector('[data-lib-tab=discover]').click());
    filterPersonal(tab);
    document
      .querySelectorAll('[data-shader-bookmark]')
      .forEach((b) => (b.onclick = () => toggleShader(b.dataset.shaderBookmark, b)));
    document
      .querySelectorAll('[data-shader-add]')
      .forEach((b) => (b.onclick = () => addShader(b.dataset.shaderAdd, b)));
    document.querySelectorAll('[data-notes]').forEach(
      (b) =>
        (b.onclick = () => {
          const item = rows.find((x) => x.slug === b.dataset.notes);
          if (item)
            resourceNotes(item, (slug, isSaved) => {
              if (isSaved) savedSet.add(slug);
              else savedSet.delete(slug);
              syncTabUI();
              if (activeTab === 'saved') loadPersonal();
            }).catch((e) => toast(e.message));
        }),
    );
    document.querySelectorAll('[data-unbm]').forEach(
      (b) =>
        (b.onclick = async () => {
          b.disabled = true;
          try {
            const out = await api('/library/' + encodeURIComponent(b.dataset.unbm) + '/bookmark', {
              method: 'PUT',
            });
            if (out.saved) savedSet.add(b.dataset.unbm);
            else savedSet.delete(b.dataset.unbm);
            toast('已取消收藏');
            syncTabUI();
            await loadPersonal();
          } catch (e) {
            b.disabled = false;
            toast(e.message);
          }
        }),
    );
    bindQuickAdd();
    bindPreview(rows);
  };

  const showTab = () => {
    syncTabUI();
    if (activeTab === 'discover') return loadDiscover(currentQuery, activeCat);
    if (activeTab === 'shaders') return loadShaders();
    return loadPersonal();
  };
  host.querySelectorAll('[data-lib-tab]').forEach(
    (btn) =>
      (btn.onclick = () => {
        const next = btn.dataset.libTab;
        if (next === activeTab) return;
        activeTab = next;
        pendingSearch = null;
        state.view = libraryPages[next];
        onPageChanged();
        history.replaceState(null, '', '#' + state.view);
        document.title = ({ draft: '我的草稿', saved: '我的收藏' }[next] || '资源库') + ' · 方块工坊';
        $('#resource-grid').replaceChildren();
        $('#shader-area').replaceChildren();
        showTab();
      }),
  );
  document.querySelectorAll('[data-cat]').forEach(
    (btn) =>
      (btn.onclick = () => {
        if (activeTab !== 'discover') return;
        page = 0;
        loadDiscover($('#findmod').value, btn.dataset.cat);
      }),
  );
  if (!search) {
    $('#online-search-form').onsubmit = (e) => {
      e.preventDefault();
      page = 0;
      loadDiscover($('#findmod').value, activeCat);
    };
    $('#reset-search').onclick = () => {
      $('#findmod').value = '';
      page = 0;
      loadDiscover('', activeCat);
    };
  }
  if (search) loadShaders();
  await showTab();
  if (remembered && host.isConnected) {
    if (activeTab === 'draft' || activeTab === 'saved') {
      $('#personal-filter input').value = remembered.personal || '';
      $('#personal-filter select').value = remembered.type || '';
      filterPersonal(activeTab);
    }
    const previous = [...host.querySelectorAll('[data-preview]')].find(
      (card) => card.dataset.preview === remembered.slug,
    );
    previous?.querySelector('.resource-open')?.focus({ preventScroll: true });
    window.scrollTo(0, remembered.scroll || 0);
    history.replaceState(null, '', location.href);
  }
}
