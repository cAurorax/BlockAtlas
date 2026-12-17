import { $, setSession, api, esc, modal, openModal, state, toast } from './player-client.js';
import { libraryPages } from '../resources/library-view.js';
import { avatarDock, bindAvatar } from '../shared/avatar-dock.js';
import { mountAssistant } from '../assistant/ai-workshop.js';
import { item, playItem, preloadCompass } from '../shared/items.js';
import { sidebar, bindRail, closeRail, activateSection } from './shell.js';
import { closeChat, openChat, openRoom } from '../chat/chat.js';
import { mountNotificationCenter } from '../social/notifications.js';
import { currentSearch, showSearch } from './quick-search.js';
import { toggleTheme, syncThemeButtons, mountBrandCube } from '../shared/voxel-3d.js';

export function createNavigation({ app, asset, fmtDownloads, head, editor, loginView, refreshVisiblePack, renderView }) {
  let assistant, legacyTool;
  function resetAssistant() {
    assistant?.destroy();
    assistant = null;
    legacyTool = null;
  }
  const pages = new Set([
    'feed',
    'friends',
    'friendsFeed',
    'mine',
    ...Object.values(libraryPages),
    'bench',
    'launch',
    'coop',
    'worlds',
    'settings',
  ]);
  function landing() {
    const search = currentSearch();
    if (search) return search.view;
    const hash = location.hash.slice(1),
      match = /^(player|post)\/([1-9]\d*)$/.exec(hash);
    if (['ai', 'vision'].includes(hash)) {
      history.replaceState(null, '', location.pathname);
      if (assistant) {
        assistant.open(hash);
        return state.view;
      }
      legacyTool = hash;
    }
    if (match) {
      state.entity = Number(match[2]);
      return match[1];
    }
    const modMatch = /^mod\/([A-Za-z0-9._~-]+)$/.exec(hash);
    if (modMatch) {
      state.modSlug = decodeURIComponent(modMatch[1]);
      return 'mod';
    }
    return pages.has(hash) ? hash : 'feed';
  }
  window.addEventListener('hashchange', () => {
    if (!state.user) return;
    const legacy = ['#ai', '#vision'].includes(location.hash);
    const next = landing();
    if (!legacy) navigate(next, false);
  });
  const brand = '<div class="brand"><div>方块工坊<small>BLOCK ATLAS</small></div></div>';
  function openQuickSearch() {
    showSearch({ modal, openModal, navigate });
  }

  function shell() {
    closeRail();
    app.innerHTML = `<aside class="sidebar" aria-label="工坊导航"><div class="rail-head">${brand}<button id="rail-toggle" type="button" aria-label="展开导航" aria-controls="rail-nav" aria-expanded="false"><span aria-hidden="true"></span></button></div><nav class="nav" id="rail-nav" aria-label="主导航">${sidebar(state.view)}</nav><div class="hud-right"><button type="button" class="hud-search-btn" id="hud-search-btn" aria-label="快速搜索" title="快速搜索（快捷键 /）">${item('vision', 18)}<span class="hud-search-txt">搜索</span><kbd>/</kbd></button><div class="rail-tools"><button type="button" class="theme-toggle" data-theme-toggle aria-label="切换明暗主题"></button></div><div class="hud-notif-slot"></div>${avatarDock(state.user, esc)}</div></aside><button type="button" id="rail-scrim" tabindex="-1" aria-label="收起导航面板"></button><main tabindex="-1"><div id="content"></div></main>`;
    document.querySelectorAll('[data-view]').forEach(
      (button) =>
        (button.onclick = () => {
          const next = button.dataset.view;
          if (next !== state.view || currentSearch()) navigate(next);
          else closeRail();
          playItem(next);
        }),
    );
    preloadCompass();
    mountBrandCube($('.rail-head .brand'));
    syncThemeButtons();
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => (btn.onclick = () => toggleTheme()));
    const qBtn = $('#hud-search-btn');
    if (qBtn) qBtn.onclick = openQuickSearch;
    bindRail();
    bindAvatar(navigate, async () => {
      try {
        await api('/auth/logout', { method: 'POST' });
        setSession(null);
        loginView();
      } catch (e) {
        toast(e.message);
      }
    });
    mountNotificationCenter({ api, esc, toast, navigate, openChat, openRoom });
    if (!assistant) {
      assistant = mountAssistant({
        state,
        api,
        toast,
        esc,
        asset,
        fmtDownloads,
        modal,
        onPackChange: refreshVisiblePack,
      });
      if (legacyTool) {
        assistant.open(legacyTool);
        legacyTool = null;
      }
    }

  }
  const hotbarOrder = ['feed', 'library', 'bench', 'launch', 'friends', 'coop', 'worlds'];
  document.addEventListener('keydown', (e) => {
    if (!state.user || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    if (e.target?.closest('input,textarea,select,[contenteditable]')) return;
    if (document.querySelector('dialog[open]')) return;
    if (e.key === '/') {
      e.preventDefault();
      openQuickSearch();
      return;
    }
    const idx = Number(e.key) - 1;
    if (idx >= 0 && idx < hotbarOrder.length && /^[1-7]$/.test(e.key)) {
      const target = hotbarOrder[idx];
      if (state.view !== target || currentSearch()) navigate(target);
      playItem(target);
    }
  });
  function isFriendsView(view) {
    return view === 'friends' || view === 'friendsFeed';
  }
  function mountFriendsPanel(content, view) {
    // Keep the heading, tab hit areas and keyboard focus in place across requests.
    if (!content.querySelector('.friends-page')) {
      content.innerHTML = `<section class="friends-page">
        ${head('好友', '', '<div class="page-head-actions"></div>')}
        <nav aria-label="好友分区" class="friends-sections">
          <button type="button" data-section="friends">好友与申请</button>
          <button type="button" data-section="friendsFeed">好友动态</button>
        </nav>
        <div id="friends-body"></div>
      </section>`;
    }
    content.querySelectorAll('.friends-sections [data-section]').forEach((button) => {
      if (button.dataset.section === view) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    const actions = content.querySelector('.page-head-actions');
    if (view === 'friends') {
      actions.innerHTML = `<button class="ghost" type="button" data-view="coop">${item('coop')}联机大厅</button>
        <button type="button" id="new-room" disabled>${item('chat')}创建群聊</button>`;
      actions.querySelector('[data-view=coop]').onclick = () => navigate('coop');
    } else {
      actions.innerHTML = `<button type="button" id="create-post">${item('edit')}发布动态</button>`;
      actions.querySelector('#create-post').onclick = () => editor();
    }
    // A detached panel makes late responses from the previous tab harmless.
    const panel = Object.assign(document.createElement('div'), { id: 'friends-body' });
    content.querySelector('#friends-body').replaceWith(panel);
    return panel;
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('#content [data-section]');
    if (b && b.dataset.section !== state.view) navigate(b.dataset.section);
  });
  async function navigate(view, update = true, filters = {}) {
    closeRail();
    if (view !== state.view && $('.chat-drawer.open')) closeChat();
    // Hash navigation and hotbar shortcuts share the mounted section tabs.
    const libraryTab = Object.keys(libraryPages).find((tab) => libraryPages[tab] === view);
    const local =
      !currentSearch() &&
      libraryTab &&
      Object.values(libraryPages).includes(state.view) &&
      $('#content [data-lib-tab="' + libraryTab + '"]');
    if (local) {
      if (view !== state.view) local.click();
      return;
    }
    const switchFriends = isFriendsView(view) && isFriendsView(state.view) && $('#content .friends-page');
    if (update)
      history.replaceState(null, '', pages.has(view) && view !== 'feed' ? '#' + view : location.pathname);
    state.view = view;
    state.page = 1;
    state.category = 'all';
    state.filters = filters;
    // Retain the hotbar, unread badge, current player and their listeners across routes.
    // Replacing only the workspace also invalidates pending requests from the old view.
    const current = $('#content');
    if (current) {
      if (!switchFriends) current.replaceWith(Object.assign(document.createElement('div'), { id: 'content' }));
      activateSection(view);
      if ($('#notif-bell')?.getAttribute('aria-expanded') === 'true') $('#notif-bell').click();
    } else shell();
    if (!switchFriends || !document.activeElement.closest('.friends-sections')) {
      document.querySelector('#app > main')?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    await renderView();
  }

  return { landing, shell, navigate, isFriendsView, mountFriendsPanel, resetAssistant, get assistant() { return assistant; } };
}
