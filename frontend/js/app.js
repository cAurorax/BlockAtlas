import { $, api, esc, modal, onSessionExpired, openModal, setSession, state, toast } from './app/player-client.js';
import { createResourceActions } from './resources/resource-actions.js';
import { createBenchView } from './packs/bench-view.js';
import { renderLibraryView } from './resources/library-view.js';
import { item } from './shared/items.js';
import { createPhotoPreview } from './shared/photo-preview/viewer.js';
import { worldsView } from './worlds/worlds.js';
import { launchView } from './launch/launch.js';
import { openConflictGraph } from './packs/conflicts.js';
import { coopView } from './coop/coop.js';
import { openSharePackTo } from './chat/chat.js';
import { modPreviewView } from './resources/mod-preview.js';
import { bustAvatar } from './shared/avatars.js';
import { renderSettingsView } from './app/settings-view.js';
import { currentSearch } from './app/quick-search.js';
import { initTheme, initFontScale, mountLivingBackdrop } from './shared/voxel-3d.js';
import { createSession } from './app/web-session.js';
import { createNavigation } from './app/web-navigation.js';
import { createPostControls } from './social/post-controls.js';
import { createPostEditor } from './social/post-editor.js';
import { createSocialViews } from './social/social-views.js';
import { createFeedView } from './social/feed-view.js';
import { installResourceImageFallback } from './resources/resource-images.js';

initTheme();
initFontScale();
mountLivingBackdrop();
installResourceImageFallback();
const app = $('#app');
const date = (value) =>
  new Date(value).toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
const visibility = { public: '公开', friends: '好友可见', private: '仅自己' };
const query = (values) =>
  new URLSearchParams(
    Object.entries(values)
      .flatMap(([k, v]) => (Array.isArray(v) ? v.map((item) => [k, item]) : [[k, v]]))
      .filter(([, v]) => v !== '' && v !== null && v !== undefined),
  );
function head(title, description, action = '') {
  const section = document.querySelector('#rail-nav [aria-current]')?.dataset.view;
  const icon = { mine: 'mine', player: 'profile', post: 'mine', settings: 'settings' }[state.view] || section;
  return `<div class="page-head"><div><h1>${icon ? item(icon, 30) : ''}${title}</h1><p>${description}</p></div>${action}</div>`;
}
const { asset, fmtDownloads, removeShader } = createResourceActions({ api, esc });

const { editor, publishCommit } = createPostEditor({
  visibility, refreshPostList,
  refreshMyPostCount: () => controls.refreshMyPostCount(),
});
const navigation = createNavigation({
  app, asset, fmtDownloads, head, editor, refreshVisiblePack, renderView,
  loginView: () => loginView(),
});
const { navigate, landing, shell, resetAssistant, isFriendsView, mountFriendsPanel } = navigation;
const { loginView, restore } = createSession({ app, resetAssistant, landing, shell, renderView });
onSessionExpired(loginView);

const openPhotos = createPhotoPreview(openModal);
const controls = createPostControls({ openPhotos, date, visibility, editor, navigate, confirmAction, refreshPostList });
const { card, bindPosts, pager, bindPager, filterBar, bindFilter } = controls;
const socialContext = { query, navigate, head, card, bindPosts, pager, bindPager };
const { playerView, singlePost, friendsView, refreshPlayerPosts } = createSocialViews({
  ...socialContext, landing, confirmAction,
});
const { feedView } = createFeedView({ ...socialContext, editor, refreshPostList, filterBar, bindFilter });

function refreshPostList() {
  if (state.view === 'player') return refreshPlayerPosts().catch((e) => toast(e.message));
  if (['feed', 'mine', 'friendsFeed'].includes(state.view)) return feedView().catch((e) => toast(e.message));
  return renderView({ silent: true });
}
function refreshVisiblePack() {
  return state.view === 'bench' ? benchView() : $('#content')?.refreshPack?.();
}

// Keep shared view dependencies stable across route changes. Page-specific
// commands stay local to the view that owns them.
const viewContext = { $, state, api, esc, toast, head, openModal };
const benchView = createBenchView({
  ...viewContext,
  confirmAction,
  modal,
  navigate,
  asset,
  removeShader,
  publishCommit,
  openConflictGraph,
  openSharePackTo,
  compose: (text) => navigation.assistant?.compose(text),
});
function libraryView(tab) {
  return renderLibraryView(
    {
      ...viewContext,
      query,
      navigate,
      landing,
      asset,
      fmtDownloads,
      removeShader,
      refreshVisiblePack,
      onPageChanged: () => navigation.assistant?.pageChanged(),
    },
    tab,
  );
}

async function renderView(opts = {}) {
  const content = $('#content');
  if (!content) return;
  const target = isFriendsView(state.view) ? mountFriendsPanel(content, state.view) : content;
  const silent = Boolean(opts && opts.silent);
  const prevScrollY = window.scrollY;
  document.body.classList.toggle('is-feed-hero', state.view === 'feed' && !currentSearch());
  if (!silent) target.innerHTML = '<div class="loading">正在加载工坊数据…</div>';
  const titles = {
    player: '玩家主页',
    post: '帖子详情',
    library: '资源库',
    libraryShaders: '资源库',
    libraryDraft: '我的草稿',
    librarySaved: '我的收藏',
    mod: 'Mod 预览',
    bench: '工作台',
    launch: '启动游戏',
    coop: '联机大厅',
    worlds: '世界存档与实机画廊',
    feed: '玩家广场',
    mine: '我的发布',
    friendsFeed: '好友动态',
    friends: '我的好友',
    settings: '账号设置',
  };
  document.title = (titles[state.view] || '玩家端') + ' · 方块工坊';
  navigation.assistant?.pageChanged();
  if (document.documentElement.dataset.service === 'cloud' && ['launch', 'coop', 'worlds'].includes(state.view)) {
    target.innerHTML = `<div class="empty" role="status"><h2>${titles[state.view]}</h2>
      <p>此功能需要访问你的游戏目录，请在本机客户端打开。</p>
      <a href="#bench">返回工作台</a></div>`;
    return;
  }
  try {
    await {
      player: playerView,
      post: singlePost,
      library: libraryView,
      libraryShaders: () => libraryView('shaders'),
      libraryDraft: () => libraryView('draft'),
      librarySaved: () => libraryView('saved'),
      mod: () =>
        modPreviewView(state.modSlug, {
          ask: ref => navigation.assistant?.compose('', ref),
          api,
          esc,
          toast,
          navigate,
          onConflicts: openConflictGraph,
        }),
      bench: benchView,
      launch: () => launchView({ api, toast, userId: state.user.id }),
      coop: () => coopView({ api, esc, toast, openModal }),
      worlds: () =>
        worldsView({
          openPhotos,
          api,
          esc,
          openModal,
          toast,
          navigate,
          defaultVisibility: state.user.default_visibility,
        }),
      feed: feedView,
      mine: feedView,
      friendsFeed: feedView,
      friends: friendsView,
      settings: () =>
        renderSettingsView({
          api,
          state,
          esc,
          toast,
          navigate,
          onProfileUpdated: () => {
            const dockImg = document.querySelector('#account-home .portrait-slot img');
            const dockName = document.querySelector('#account-home .player-name b');
            if (dockImg && state.user?.avatar_url) dockImg.src = bustAvatar(state.user.avatar_url);
            if (dockName && state.user?.nickname) dockName.textContent = state.user.nickname;
          },
          onPasswordChanged: () => {
            setSession(null);
            loginView();
            toast('密码已更新，请重新登录');
          },
        }),
    }[state.view]();
    if (target.isConnected && target === content) target.dataset.arrive = '';
    if (silent && target.isConnected) window.scrollTo(0, prevScrollY);
  } catch (error) {
    if (state.user && target.isConnected)
      target.innerHTML = `<div class="empty">${esc(error.message)}<br><button id="retry">重新加载</button></div>`;
    if ($('#retry')) $('#retry').onclick = renderView;
  }
}
function confirmAction(title, description, action, onDone = null) {
  openModal(
    title,
    `<p class="side-copy">${description}</p><div class="modal-actions"><button class="ghost" id="cancel">取消</button><button class="danger" id="confirm">确认${title}</button></div>`,
  );
  $('#cancel').onclick = () => modal.close();
  $('#confirm').onclick = async () => {
    const b = $('#confirm');
    b.disabled = true;
    try {
      await action();
      modal.close();
      if (onDone) await onDone();
    } catch (e) {
      toast(e.message);
      b.disabled = false;
    }
  };
}

await restore();

export { api, esc, openModal, toast, state, navigate };
