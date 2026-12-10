import {avatarDock,bindAvatar} from './avatar-dock.js';
import {workshop} from './ai-workshop.js';
import {mark,sidebar,bindRail,closeRail} from './shell.js';
import {visionView} from './vision.js';
import {worldsView} from './worlds.js';
import {launchView} from './launch.js';
import {packCard,packEditor} from './pack-posts.js';
import {openConflictGraph} from './conflicts.js';
import {coopView} from './coop.js';
import {openChat,openRoom,openSharePackTo,openCreateRoom} from './chat.js';
import {modPreviewView} from './mod-preview.js';
import {renderPresetBar} from './pack-presets.js';
import {mountNotificationCenter} from './notifications.js';
import {renderHealthDashboard} from './pack-health.js';
import {openCommunityTreeModal} from './pack-tree.js';
import {renderPortalLeft,renderPortalRight} from './portal-widgets.js';
import {avatarUrl,bustAvatar,setProfileMap,userProfileMeta} from './avatars.js';
import {renderSettingsView} from './settings-view.js';
import {renderShaderLibrary,shaderCard} from './shader-library.js';
import {videoTimelineMarkup,mountVideoTimelines,mountMarkerEditor,postMarkers} from './video-timeline.js';
import {initTheme,initFontScale,toggleTheme,syncThemeButtons,mountVoxelDiorama,mountBrandCube,mountPixelParticles,mountLivingBackdrop,mountTypewriter,bindTiltCards} from './voxel-3d.js';
initTheme();
initFontScale();
mountLivingBackdrop();
const $ = (selector, root = document) => root.querySelector(selector);
const app = $("#app");
const modal = $("#modal");
const state = {
  user: null,
  view: "feed",
  page: 1,
  filters: {},
  posts: [],
  reply: null,
  modSlug: "",
};
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const date = (value) =>
  new Date(value).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
const mediaSrc=(url)=>adminPage?url+"?token="+encodeURIComponent(sessionStorage.getItem("atlas-admin")||""):url;
const visibility = { public: "公开", friends: "好友可见", private: "仅自己" };
const query = (values) =>
  new URLSearchParams(
    Object.entries(values).filter(
      ([, v]) => v !== "" && v !== null && v !== undefined,
    ),
  );
let toastTimer;
function toast(message) {
  $("#toast").textContent = message;
  $("#toast").style.display = "block";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").style.display = "none"), 3200);
}
async function api(path, options = {}) {
  const config = {
    ...options,
    credentials: adminPage ? "omit" : "same-origin",
    headers: { ...(adminPage ? {Authorization:"Bearer "+(sessionStorage.getItem("atlas-admin")||"")} : {}), ...options.headers },
  };
  if (options.body && !(options.body instanceof FormData)) {
    config.headers["Content-Type"] = "application/json";
    config.body = JSON.stringify(options.body);
  }
  const response = await fetch("/api" + path, config);
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      state.user = null;
      modal.close();
      loginView();
    }
    throw new Error(
      typeof result.detail === "string"
        ? result.detail
        : "输入格式有误，请检查长度、格式和必填项",
    );
  }
  return result;
}
const pages=new Set(['feed','friends','friendsFeed','mine','library','libraryShaders','vision','ai','bench','launch','coop','worlds','settings']);
function landing(){
  const hash=location.hash.slice(1),match=/^(player|post)\/([1-9]\d*)$/.exec(hash);
  if(match){state.entity=Number(match[2]);return match[1]}
  const modMatch=/^mod\/([A-Za-z0-9._~-]+)$/.exec(hash);
  if(modMatch){state.modSlug=decodeURIComponent(modMatch[1]);return 'mod'}
  return pages.has(hash)?hash:'feed';
}
window.addEventListener('hashchange',()=>{if(state.user&&!adminPage)navigate(landing(),false)});
const adminPage = location.pathname === "/admin";
const brand =
  '<div class="brand">'+mark+'<div>方块工坊<small>BLOCK ATLAS</small></div></div>';
function loginView(register = false) {
  closeRail();
  document.body.classList.remove("is-feed-hero");
  app.innerHTML = `<div class="login"><section class="login-art">${brand}<div class="login-hero-copy"><span class="mc-pill">MINECRAFT JAVA 1.20.1 · FABRIC</span><h1>下一站，<br>你的世界。</h1><p>发现玩法，智能组包，与朋友分享你的 Minecraft 世界。</p></div><div class="login-stage" aria-label="3D 方块浮岛展示"></div><div class="art-circles"></div></section><section class="login-form"><div class="login-form-box"><div class="login-top-bar"><span class="eyebrow">BLOCK ATLAS</span><button type="button" class="theme-toggle theme-toggle-pill" data-theme-toggle aria-label="切换明暗主题"></button></div><h2>${register ? "注册玩家账号" : "欢迎回来"}</h2><p class="sub">${register ? "创建账号，与朋友分享存档里的故事" : "登录方块工坊，看看今天有什么新鲜事"}</p><form id="login-form"><label for="username">用户名</label><input id="username" name="username" autocomplete="username" placeholder="3–30 位字母、数字或下划线" required minlength="3" maxlength="30" pattern="[A-Za-z0-9_]+">${register ? '<label for="nickname">昵称</label><input id="nickname" name="nickname" required maxlength="24" placeholder="朋友们怎么称呼你">' : ""}<label for="password">密码</label><input id="password" name="password" type="password" autocomplete="${register ? "new-password" : "current-password"}" placeholder="8–72 位密码" required minlength="8" maxlength="72"><div id="login-error"></div><button type="submit">${register ? "注册账号" : "登 录"}　→</button></form><div class="login-switch">${register ? "已有账号？" : "还没有账号？"}<button id="switch-login">${register ? "返回登录" : "立即注册"}</button></div><div class="demo">本地演示账号 <button data-demo="alice">普通用户</button><button data-demo="admin">管理员</button><br>用户 alice / Alice123!　管理员 admin / Admin123!</div></div></section></div>`;
  if (adminPage){$(".login-art h1").textContent="工坊管理台";$(".login-art p").textContent="用户、内容审核与社区运营";$(".login-switch").hidden=true;}
  $(".demo").innerHTML='<details class="demo-options"><summary>使用演示账号</summary><div><button type="button" data-demo="alice">北岸松林</button> <button type="button" data-demo="bob">林地巡游者</button></div></details>';
  mountBrandCube($(".login-art .brand"));
  mountPixelParticles($(".login-art"), { count: 28 });
  mountVoxelDiorama($(".login-stage"), { preset: "login" });
  syncThemeButtons();
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => (btn.onclick = () => toggleTheme()));
  $("#switch-login").onclick = () => loginView(!register);
  document.querySelectorAll("[data-demo]").forEach(
    (button) =>
      (button.onclick = () => {
        $("#username").value = button.dataset.demo;
        $("#password").value =
          button.dataset.demo === "admin" ? "Admin123!" : button.dataset.demo==="bob"?"Bob12345!":"Alice123!";
      }),
  );
  $("#login-form").onsubmit = async (event) => {
    event.preventDefault();
    const button = $("button[type=submit]", event.target);
    button.disabled = true;
    try {
      const data = Object.fromEntries(new FormData(event.target));
      if (register) await api("/auth/register", { method: "POST", body: data });
      const result = await api("/auth/login", {
        method: "POST",
        body: { username: data.username, password: data.password },
      });
      if(adminPage)sessionStorage.setItem("atlas-admin",result.token);
      if ((result.user.role==="admin")!==adminPage){await api("/auth/logout",{method:"POST"});throw Error(adminPage?"请使用管理员账号":"管理员请从 /admin 登录");}
      state.user = result.user;
      await loadProfiles();
      state.view = result.user.role === "admin" ? "dashboard" : landing();
      state.filters = {};
      state.page = 1;
      shell();
      await renderView();
    } catch (error) {
      $("#login-error").innerHTML =
        `<p class="error">${esc(error.message)}</p>`;
    } finally {
      button.disabled = false;
    }
  };
}
function openQuickSearch() {
  openModal("快速检索", `<form id="hud-q-form" class="hud-search-modal">
    <input id="hud-q-input" name="q" autofocus placeholder="输入 Mod 名称、中文玩法或动态关键词…" maxlength="80">
    <div class="hud-search-actions">
      <button type="submit" data-qmode="feed">搜玩家动态</button>
      <button type="button" class="ghost" id="hud-q-mod">搜 Modrinth 云端</button>
    </div>
    <div class="hud-search-jumps">
      <button type="button" class="small ghost" data-qgo="library">🌐 资源库</button>
      <button type="button" class="small ghost" data-qgo="bench">⚒️ 整合包工作台</button>
      <button type="button" class="small ghost" data-qgo="vision">🔍 画面找玩法</button>
      <button type="button" class="small ghost" data-qgo="launch">▶ 启动控制台</button>
    </div>
  </form>`);
  const input = $("#hud-q-input");
  setTimeout(() => input?.focus(), 40);
  $("#hud-q-form").onsubmit = async (e) => {
    e.preventDefault();
    const val = (input?.value || "").trim();
    modal.close();
    if (state.view !== "feed") await navigate("feed");
    state.filters = val ? { q: val } : {};
    state.page = 1;
    await renderView();
  };
  $("#hud-q-mod").onclick = async () => {
    const val = (input?.value || "").trim();
    modal.close();
    if (state.view !== "library") await navigate("library");
    const modInput = $("#findmod");
    if (modInput && val) {
      modInput.value = val;
      $("#online-search-form")?.requestSubmit();
    }
  };
  document.querySelectorAll("[data-qgo]").forEach((b) => {
    b.onclick = () => {
      modal.close();
      navigate(b.dataset.qgo);
    };
  });
}

function shell() {
  closeRail();
  const isAdmin = state.user.role === "admin";
  app.innerHTML = `<aside class="sidebar" aria-label="工坊导航"><div class="rail-head">${brand}<button id="rail-toggle" type="button" aria-label="展开导航" aria-controls="rail-nav" aria-expanded="false"><span aria-hidden="true"></span></button></div><nav class="nav" id="rail-nav" aria-label="主导航">${sidebar(state.view)}</nav><div class="hud-right">${isAdmin ? '' : '<button type="button" class="hud-search-btn" id="hud-search-btn" aria-label="快速搜索" title="快速搜索（快捷键 /）"><span aria-hidden="true">⌕</span><span class="hud-search-txt">搜索</span><kbd>/</kbd></button>'}<div class="rail-tools"><button type="button" class="theme-toggle" data-theme-toggle aria-label="切换明暗主题"></button></div>${isAdmin ? '' : '<div class="hud-notif-slot"></div>'}${avatarDock(state.user,esc)}</div></aside><button type="button" id="rail-scrim" tabindex="-1" aria-label="收起导航面板"></button><main tabindex="-1"><div id="content"></div></main>`;
  document
    .querySelectorAll("[data-view]")
    .forEach(
      (button) => (button.onclick = () => navigate(button.dataset.view)),
    );
  mountBrandCube($(".rail-head .brand"));
  syncThemeButtons();
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => (btn.onclick = () => toggleTheme()));
  const qBtn = $("#hud-search-btn");
  if (qBtn) qBtn.onclick = openQuickSearch;
  bindRail();
  bindAvatar(navigate,async()=>{try{await api("/auth/logout",{method:"POST"});state.user=null;loginView()}catch(e){toast(e.message)}});
  if(!isAdmin)mountNotificationCenter({api,esc,toast,navigate,openChat,openRoom});
  if(!window.__atlasHotbarKeys){
    window.__atlasHotbarKeys=true;
    const hotbarOrder=['feed','library','ai','bench','launch','friends','coop','worlds'];
    document.addEventListener('keydown',e=>{
      if(!state.user||adminPage||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;
      if(e.target?.closest('input,textarea,select,[contenteditable]'))return;
      if(document.querySelector('dialog[open]'))return;
      if(e.key==='/'){e.preventDefault();openQuickSearch();return;}
      const idx=Number(e.key)-1;
      if(idx>=0&&idx<hotbarOrder.length&&/^[1-8]$/.test(e.key)){
        const target=hotbarOrder[idx];
        if(state.view!==target)navigate(target);
      }
    });
  }
}
function friendsNav(view){
  return `<nav aria-label="好友分区" class="friends-sections"><button data-section="friends" ${view==='friends'?'aria-current="page"':''}>好友与申请</button><button data-section="friendsFeed" ${view==='friendsFeed'?'aria-current="page"':''}>好友动态</button></nav>`;
}
document.addEventListener('click',e=>{const b=e.target.closest('#content [data-section]');if(b&&b.dataset.section!==state.view)navigate(b.dataset.section)});
async function navigate(view,update=true) {
  closeRail();
  if(update)history.replaceState(null,"",pages.has(view)&&view!=="feed"?"#"+view:location.pathname);
  state.view = view;
  state.page = 1;
  state.filters = {};
  shell();
  document.querySelector("#app > main")?.focus({preventScroll:true});
  window.scrollTo(0,0);
  await renderView();
}
function head(title, description, action = "") {
  return `<div class="page-head"><div><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
}
async function renderView(opts = {}) {
  const target = $("#content");
  if (!target) return;
  const silent = Boolean(opts && opts.silent);
  const prevScrollY = window.scrollY;
  document.body.classList.toggle("is-feed-hero", state.view === "feed" && !adminPage);
  if (!silent) target.innerHTML = '<div class="loading">正在加载工坊数据…</div>';
  const titles = {
    player:"玩家主页",post:"帖子详情",ai:"AI 工坊",vision:"画面找玩法",reports:"举报处理",library:"资源库",libraryShaders:"资源库",mod:"Mod 预览",bench:"整合包工作台",launch:"启动游戏",coop:"联机大厅",worlds:"世界存档与实机画廊",feed: "玩家广场",
    mine: "我的帖子",
    friendsFeed: "好友动态",
    friends: "我的好友",
    settings: "账号设置",
    dashboard: "数据概览",
    manage: "内容管理",
    users: "用户管理",
    words: "敏感词管理",
    audit: "操作日志",
  };
  document.title=(titles[state.view]||"玩家端")+" · 方块工坊";
  try {
    await {
      player:playerView,post:singlePost,ai:()=>workshop({api,navigate}),vision:()=>visionView({api,navigate,toast}),reports:reportsView,library:libraryView,libraryShaders:()=>libraryView('shaders'),mod:()=>modPreviewView(state.modSlug,{api,esc,toast,navigate,onConflicts:()=>openConflictGraph()}),bench:benchView,launch:()=>launchView({api,toast,userId:state.user.id}),coop:()=>coopView({api,esc,toast,openModal,navigate}),worlds:()=>worldsView({api,esc,openModal,toast,navigate}), feed: feedView,
      mine: feedView,
      friendsFeed: feedView,
      friends: friendsView,
      settings: () => renderSettingsView({
        api,
        state,
        esc,
        toast,
        navigate,
        onProfileUpdated: () => {
          const dockImg = document.querySelector("#account-home .portrait-slot img");
          const dockName = document.querySelector("#account-home .player-name b");
          if (dockImg && state.user?.avatar_url) dockImg.src = bustAvatar(state.user.avatar_url);
          if (dockName && state.user?.nickname) dockName.textContent = state.user.nickname;
        },
        onPasswordChanged: () => {
          if (adminPage) sessionStorage.removeItem("atlas-admin");
          state.user = null;
          loginView();
          toast("密码已更新，请重新登录");
        },
      }),
      dashboard: dashboardView,
      manage: manageView,
      users: usersView,
      words: wordsView,
      audit: auditView,
    }[state.view]();
    if(target.isConnected){
      if(state.view==='friends'||state.view==='friendsFeed'){target.querySelector('.page-head')?.insertAdjacentHTML('afterend',friendsNav(state.view));}
    }
    if(target.isConnected)target.dataset.arrive="";
    if (silent && target.isConnected) window.scrollTo(0, prevScrollY);
  } catch (error) {
    if (state.user && $("#content"))
      $("#content").innerHTML =
        `<div class="empty">${esc(error.message)}<br><button id="retry">重新加载</button></div>`;
    if ($("#retry")) $("#retry").onclick = renderView;
  }
}
function filterBar() {
  return `<form id="filter" class="filter"><input name="q" aria-label="搜索文字" placeholder="⌕  搜索动态文字" value="${esc(state.filters.q || "")}"><input name="tag" aria-label="标签" placeholder="标签" value="${esc(state.filters.tag || "")}"><input type="date" name="start" aria-label="开始日期" value="${esc(state.filters.start || "")}"><input type="date" name="end" aria-label="结束日期" value="${esc(state.filters.end || "")}"><button type="submit">筛选</button><button type="button" id="reset-filter" class="ghost">重置</button></form>`;
}
function bindFilter() {
  $("#filter").onsubmit = (event) => {
    event.preventDefault();
    state.filters = Object.fromEntries(new FormData(event.target));
    state.page = 1;
    renderView({ silent: true });
  };
  $("#reset-filter").onclick = () => {
    state.filters = {};
    state.page = 1;
    renderView({ silent: true });
  };
}
function pager(total, size = 12) {
  const pages = Math.max(1, Math.ceil(total / size));
  return `<div class="pagination"><button class="small ghost" id="previous" ${state.page <= 1 ? "disabled" : ""}>上一页</button><small>${state.page} / ${pages} 页 · 共 ${total} 条</small><button class="small ghost" id="next" ${state.page >= pages ? "disabled" : ""}>下一页</button></div>`;
}
function bindPager() {
  $("#previous").onclick = () => {
    state.page--;
    renderView({ silent: true });
  };
  $("#next").onclick = () => {
    state.page++;
    renderView({ silent: true });
  };
}
function starScoreMarkup(post) {
  return post.rating_count ? `★ ${post.rating_avg.toFixed(1)} <small>(${post.rating_count})</small>` : '<span class="muted">暂无评分</span>';
}
function starRaterMarkup(post, own) {
  const score = starScoreMarkup(post);
  const stars = !own && !post.hidden
    ? `<span class="star-rater" data-rate-post="${post.id}" role="group" aria-label="给动态评分">${[1,2,3,4,5].map(n => `<button type="button" class="star-btn ${Number(post.my_rating || 0) >= n ? 'on' : ''}" data-star="${n}" aria-label="${n} 星" title="${n} 星">★</button>`).join('')}</span>`
    : '';
  return `<span class="post-score">${score}</span>${stars}`;
}
function syncPostRatingUI(updated) {
  if (!updated) return;
  const idx = state.posts.findIndex((p) => p.id === updated.id);
  if (idx >= 0) {
    state.posts[idx] = {
      ...state.posts[idx],
      rating_avg: updated.rating_avg,
      rating_count: updated.rating_count,
      my_rating: updated.my_rating,
    };
  }
  document.querySelectorAll(`[data-post-id="${updated.id}"]`).forEach((cardEl) => {
    const scoreEl = cardEl.querySelector(".post-score");
    if (scoreEl) scoreEl.innerHTML = starScoreMarkup(updated);
    const mine = Number(updated.my_rating || 0);
    cardEl.querySelectorAll(".star-rater [data-star]").forEach((btn) => {
      btn.classList.toggle("on", mine >= Number(btn.dataset.star));
    });
  });
}

function card(post,detail=false) {
  const own=post.user_id===state.user.id;
  const controls=own?`<button data-edit="${post.id}">编辑帖子</button><button data-delete="${post.id}">删除帖子</button>`:`<button data-report="${post.id}">举报帖子</button>`;
  const lines=post.content.split("\n"), title=lines.shift()||"",body=lines.join("\n").trim(), split=title.length<=70;
  const titleText=esc((split?title:post.content)||"查看媒体帖");
  const titleMarkup=detail?titleText:`<a href="#post/${post.id}" class="post-open">${titleText}</a>`;
  const tag=post.tags.map(t=>`<span>#${esc(t)}</span>`).join(" ");
  const hasVideo=post.media.some(x=>x.kind==="video");
  const markers=postMarkers(post);
  const hasTimeline=hasVideo;
  const videoPoster=post.mod_slug==="fallingtree"&&post.media.some(x=>x.kind==="video"&&post.content.includes("林场日志"))?'/static/images/tree.png':'';
  const visPill=post.visibility==='public'?'':`<span class="post-vis-pill">${visibility[post.visibility]}</span>`;
  const hiddenPill=post.hidden?'<span class="badge">已下架</span>':'';

  if (detail) {
    let usedTimeline=false;
    const media=post.media.map(m=>{
      if(m.kind==="video"&&hasTimeline&&!usedTimeline){
        usedTimeline=true;
        return videoTimelineMarkup(post,mediaSrc(m.url),{detail:true,poster:videoPoster});
      }
      return m.kind==="video"?`<video controls playsinline preload="metadata" ${videoPoster?`poster="${videoPoster}"`:""} src="${mediaSrc(m.url)}"></video>`:`<img src="${mediaSrc(m.url)}" alt="${esc(post.nickname)}的实机截图" loading="lazy" data-photo="${mediaSrc(m.url)}">`;
    }).join("");
    const extras=!hasTimeline&&post.mod_slug?`<div class="post-attachment"><button data-jump="${post.effect_second}">${esc(post.mod_slug)}${hasVideo?' · '+post.effect_second+'s':''}</button><button data-copy="${esc(post.mod_slug)}" title="加入整合包草稿">＋ 加入草稿</button></div>`:"";
    const pack=packCard(post,false);
    return `<article class="post journal-card" data-post-id="${post.id}"><div class="post-head"><a class="avatar author-face" href="#player/${post.user_id}" aria-label="查看${esc(post.nickname)}的主页"><img src="${esc(avatarUrl(post.user_id))}" alt=""></a><div class="author"><a class="author-link" href="#player/${post.user_id}"><strong>${esc(post.nickname)}</strong></a><small>${date(post.created_at)}${post.visibility==='public'?'':' · '+visibility[post.visibility]}</small></div>${hiddenPill}<details class="post-options"><summary aria-label="更多帖子操作" title="更多帖子操作">···</summary><div>${controls}</div></details></div>
      ${media?`<div class="media-grid ${post.media.length===1?'one':''}">${media}</div>`:''}
      <div class="journal-copy">${split?`<h3 class="post-text">${titleMarkup}</h3>${body?`<p>${esc(body)}</p>`:''}`:`<p class="post-text">${titleMarkup}</p>`}${tag?`<div class="journal-tags">${tag}</div>`:''}</div>
      ${pack||extras?`<div class="post-detail-comps">${extras}${pack}</div>`:''}
      <div class="post-footer">${starRaterMarkup(post,own)}<button type="button" class="comment-pill" data-comments="${post.id}">💬 ${post.comment_count}</button></div></article>`;
  }

  const firstMedia=post.media[0];
  const videoMedia=hasTimeline?post.media.find(m=>m.kind==="video"):null;
  const thumb=!hasTimeline&&firstMedia
    ? `<div class="post-thumb">${firstMedia.kind==="video"?`<video controls playsinline preload="metadata" ${videoPoster?`poster="${videoPoster}"`:""} src="${mediaSrc(firstMedia.url)}"></video>`:`<img src="${mediaSrc(firstMedia.url)}" alt="${esc(post.nickname)}的实机截图" loading="lazy" data-photo="${mediaSrc(firstMedia.url)}">`}${post.media.length>1?`<span class="thumb-count">+${post.media.length-1}</span>`:''}</div>`
    : '';
  const showcase=videoMedia?`<div class="post-video-showcase">${videoTimelineMarkup(post,mediaSrc(videoMedia.url),{detail:false,poster:videoPoster})}</div>`:'';
  const modPill=!hasTimeline&&post.mod_slug
    ? `<span class="post-mod-pill"><button type="button" data-jump="${post.effect_second}">🧩 ${esc(post.mod_slug)}${hasVideo?' · '+post.effect_second+'s':''}</button><button type="button" class="mod-add-mini" data-copy="${esc(post.mod_slug)}" title="加入整合包草稿">＋</button></span>`
    : '';
  const packPill=packCard(post,true);
  const compRow=(modPill||packPill)?`<div class="post-comp-row">${modPill}${packPill}</div>`:'';
  const excerptBody=split?body:'';

  return `<article class="post journal-card ${thumb?'has-thumb':'no-thumb'} ${showcase?'has-video-timeline':''}" data-post-id="${post.id}">
    <div class="post-main">
      <div class="post-title-row"><span class="post-accent" aria-hidden="true"></span><h3 class="post-text">${titleMarkup}</h3>${hiddenPill}<details class="post-options"><summary aria-label="更多帖子操作" title="更多帖子操作">···</summary><div>${controls}</div></details></div>
      <div class="post-meta-row"><a class="avatar author-face" href="#player/${post.user_id}" aria-label="查看${esc(post.nickname)}的主页"><img src="${esc(avatarUrl(post.user_id))}" alt=""></a><a class="author-link" href="#player/${post.user_id}"><strong>${esc(post.nickname)}</strong></a><span class="post-date">${date(post.created_at)}</span>${visPill}${tag?`<div class="journal-tags">${tag}</div>`:''}</div>
      ${excerptBody?`<p class="post-excerpt">${esc(excerptBody)}</p>`:''}
      ${showcase}
      ${compRow}
      <div class="post-footer">${starRaterMarkup(post,own)}<button type="button" class="comment-pill" data-comments="${post.id}">💬 ${post.comment_count}</button></div>
    </div>
    ${thumb}
  </article>`;
}
const relationLabels={none:"＋ 申请好友",outgoing:"已申请 · 等待确认",incoming:"接受好友申请",accepted:"已是好友",self:"这是你自己"};
function socialBack(fallback){const b=$("#social-back");b.onclick=()=>{if(history.state?.atlasFrom)history.back();else navigate(fallback)}}
document.addEventListener('click',e=>{
  const link=e.target.closest('a[href^="#player/"],a[href^="#post/"]');
  if(!link||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||e.defaultPrevented)return;
  e.preventDefault();if(location.hash===link.hash)return;
  history.pushState({atlasFrom:true},'',link.hash);navigate(landing(),false);
});
async function playerView(){
  const target=$("#content"),uid=state.entity;
  const [p,posts]=await Promise.all([api('/players/'+uid),api('/posts?author_id='+uid+'&page='+state.page)]);
  if(!target.isConnected)return;state.posts=posts.items;
  const canAct=p.relationship==='none'||p.relationship==='incoming';
  const meta=userProfileMeta(uid);
  const subParts=[`@${esc(p.username)}`,meta?.mc_id?`MC: ${esc(meta.mc_id)}`:'',meta?.playstyle?`# ${esc(meta.playstyle)}`:''].filter(Boolean).join(' · ');
  target.innerHTML=`<button class="identity-back" id="social-back">‹ 返回</button><header class="player-banner"><img src="${esc(avatarUrl(uid))}" alt=""><div><h1>${esc(p.nickname)}</h1><small>${subParts}</small>${meta?.bio?`<p class="player-bio-line">${esc(meta.bio)}</p>`:''}</div>${canAct?`<button id="player-request">${relationLabels[p.relationship]}</button>`:`<span class="relationship">${relationLabels[p.relationship]}</span>`}</header>
    <div class="journal-bar"><h2>发布的动态 <small>${posts.total}</small></h2></div><div class="journal-stream">${posts.items.map(x=>card(x)).join('')||'<p class="empty">暂时没有可查看的动态。</p>'}</div>${posts.total>12?pager(posts.total):''}`;
  socialBack('feed');bindPosts();if(posts.total>12)bindPager();
  if(canAct)$("#player-request").onclick=async e=>{const btn=e.currentTarget;btn.disabled=true;
    try{const incoming=p.relationship==='incoming';await api(incoming?'/friends/'+p.friend_id:'/friends',{method:incoming?'PUT':'POST',body:incoming?{action:'accept'}:{user_id:uid}});toast(incoming?'已成为好友':'好友申请已发送')}
    catch(err){toast(err.message)}finally{if(target.isConnected)await renderView({ silent: true })}};
}
async function singlePost(){
  const target=$("#content"),id=state.entity;
  const [p,comments]=await Promise.all([api('/posts/'+id),api('/posts/'+id+'/comments')]);if(!target.isConnected)return;state.posts=[p];
  target.innerHTML=`<div class="story-detail"><button class="identity-back" id="social-back">‹ 返回</button><h1>帖子详情</h1>${card(p,true)}
    <section class="panel"><h2>评论 · ${comments.length}</h2>${comments.map(x=>`<div class="story-comment"><a href="#player/${x.user_id}">${esc(x.nickname)}</a>${x.parent_id?' · 回复 '+esc(comments.find(y=>y.id===x.parent_id)?.nickname||'评论'):''}<p>${esc(x.content)}</p></div>`).join('')||'<p>暂时还没有评论。</p>'}<button data-comments="${p.id}">写评论 / 回复</button></section></div>`;
  socialBack('feed');bindPosts();
}
async function feedView() {
  const scope =
    state.view === "mine"
      ? "mine"
      : state.view === "friendsFeed"
        ? "friends"
        : "all";
  const feedTarget=$("#content"),entry=state.view;
  const result = await api(
    "/posts?" + query({ ...state.filters, page: state.page, scope }),
  );
  if(!feedTarget.isConnected||state.view!==entry)return;
  state.posts=result.items;
  const publicFeed=state.view==="feed",title=publicFeed?"玩家广场":state.view==="mine"?"我的发布":"好友";
  const anyFilters=Object.values(state.filters).some(Boolean);

  if (!publicFeed) {
    $("#content").innerHTML=`<section class="journal">${head(title,"",'<button id="create-post">＋ 发布动态</button>')}<div class="journal-bar"><h2>${anyFilters?'筛选结果':'最新动态'} <small>${result.total}</small></h2><button class="filter-trigger" id="filter-toggle" aria-expanded="${anyFilters}" aria-controls="filter-panel">搜索与筛选${anyFilters?' · 已应用':''}</button></div><div id="filter-panel" ${anyFilters?'':'hidden'}>${filterBar()}</div><div class="journal-stream">${result.items.map(p=>card(p)).join('')||'<div class="empty">这里还没有动态。</div>'}</div>${result.total>12?pager(result.total):''}</section>`;
    feedTarget.querySelectorAll('.journal-card').forEach((el,i)=>el.style.setProperty('--i',i));
    bindTiltCards(feedTarget,'.journal-card',2.0);
    $("#filter-toggle").onclick=e=>{const panel=$("#filter-panel");panel.hidden=!panel.hidden;e.currentTarget.setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden)panel.querySelector('input').focus()};
    bindFilter();
    if(result.total>12)bindPager();
    bindPosts();$("#create-post").onclick=()=>editor();
    return;
  }

  const quickTabs=[
    ['all','🏠 全部'],
    ['video','🎞 视频'],
    ['image','🖼 截图'],
    ['pack','📦 含整包'],
    ['top','⭐ 高分'],
  ];
  let activeQuick='all';
  const heroHtml=`<section class="landscape-title portal-hero">
    <div class="portal-hero-inner">
      <div class="hero-copy">
        <span class="mc-pill">OVERWORLD · ${result.total} 条玩法动态 · 1.20.1 FABRIC</span>
        <h1>Welcome, BlockAtlas!</h1>
        <p class="hero-typewriter"><span id="hero-typed"></span><i class="type-caret" aria-hidden="true"></i></p>
        <div class="hero-actions">
          <button id="create-post">＋ 发布动态</button>
          <button type="button" class="ghost hero-sec-btn" data-hero-go="launch">▶ 启动控制台</button>
          <button type="button" class="ghost hero-sec-btn" id="hero-tree-btn">🌿 演化图谱</button>
        </div>
      </div>
      <div class="hero-voxel-stage" aria-label="3D 浮岛方块展示"></div>
    </div>
    <a aria-label="查看封面图来源：Iris" href="https://modrinth.com/mod/iris/gallery" title="封面：Iris / Wide Mountain" target="_blank" rel="noopener">Iris ↗</a>
  </section>`;

  $("#content").innerHTML=`<section class="journal portal-shell">${heroHtml}
    <div class="portal-layout">
      <aside class="portal-left" id="portal-left"></aside>
      <div class="portal-center">
        <div class="panel portal-catbar">
          <div class="portal-cat-pills" role="group" aria-label="快捷分类">
            ${quickTabs.map(([k,l])=>`<button type="button" class="${k==='all'?'active':''}" data-pcat="${k}">${l}</button>`).join('')}
          </div>
          <button class="filter-trigger" id="filter-toggle" aria-expanded="${anyFilters}" aria-controls="filter-panel">搜索与筛选${anyFilters?' · 已应用':''}</button>
        </div>
        <div id="filter-panel" ${anyFilters?'':'hidden'}>${filterBar()}</div>
        <div class="journal-stream" id="journal-stream"></div>
        ${result.total>12?pager(result.total):''}
      </div>
      <aside class="portal-right" id="portal-right"></aside>
    </div>
  </section>`;

  const paintStream=()=>{
    let list=result.items;
    if(activeQuick==='video')list=list.filter(p=>p.media.some(m=>m.kind==='video'));
    else if(activeQuick==='image')list=list.filter(p=>p.media.some(m=>m.kind==='image'));
    else if(activeQuick==='pack')list=list.filter(p=>Boolean(p.pack));
    else if(activeQuick==='top')list=[...list].sort((a,b)=>(b.rating_avg||0)-(a.rating_avg||0));
    const stream=$("#journal-stream");
    if(!stream)return;
    stream.innerHTML=list.map(p=>card(p)).join('')||'<div class="empty">当前分类暂无动态，切换其他分类看看。</div>';
    stream.querySelectorAll('.journal-card').forEach((el,i)=>el.style.setProperty('--i',i));
    bindPosts();
    bindTiltCards(stream,'.journal-card',1.8);
  };

  paintStream();
  mountPixelParticles($(".landscape-title"),{count:24});
  mountVoxelDiorama($(".hero-voxel-stage"),{preset:"skyisland"});
  mountTypewriter($("#hero-typed"),[
    "发现高口碑 1.20.1 Fabric 玩法、截图与整合包",
    "点一点右上 3D 红石灯 · 拖拽旋转浮空草方块岛",
    "AI 截图溯源 × 一键优化健康度 × 演化图谱",
  ]);
  renderPortalLeft($("#portal-left"),{
    user:state.user,posts:result.items,api,esc,navigate,
    onCreatePost:()=>editor(),
    onTagPick:(tag)=>{state.filters={...state.filters,tag};state.page=1;renderView({ silent: true });},
  });
  renderPortalRight($("#portal-right"),{
    totalPosts:result.total,navigate,
    openTree:()=>openCommunityTreeModal({api,toast,navigate}),
  });

  feedTarget.querySelectorAll('[data-pcat]').forEach(btn=>btn.onclick=()=>{
    activeQuick=btn.dataset.pcat;
    feedTarget.querySelectorAll('[data-pcat]').forEach(b=>b.classList.toggle('active',b===btn));
    paintStream();
  });
  feedTarget.querySelectorAll('[data-hero-go]').forEach(btn=>btn.onclick=()=>navigate(btn.dataset.heroGo));
  $("#hero-tree-btn")?.addEventListener('click',()=>openCommunityTreeModal({api,toast,navigate}));
  $("#filter-toggle").onclick=e=>{const panel=$("#filter-panel");panel.hidden=!panel.hidden;e.currentTarget.setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden)panel.querySelector('input').focus()};
  bindFilter();
  if(result.total>12)bindPager();
  $("#create-post").onclick=()=>editor();
}
// A contextual post menu closes after a command, on outside click, or with Escape.
document.addEventListener("click",e=>{
  document.querySelectorAll(".post-options[open]").forEach(menu=>{
    if(!menu.contains(e.target)||e.target.closest("button"))menu.open=false;
  });
});
document.addEventListener("keydown",e=>{
  if(e.key!=="Escape" || document.querySelector("dialog[open]"))return;
  const menu=document.querySelector(".post-options[open]");
  if(menu){menu.open=false;menu.querySelector("summary").focus();}
});
function bindPosts() {
  document.querySelectorAll('.journal-card').forEach(el=>{el.onclick=e=>{if(e.target.closest('a,button,details,select,input,img,video,.star-rater,.vt-player,.vt-stage,.vt-rail,.vt-capsules,.vt-overlay')||window.getSelection()?.toString())return;el.querySelector('.post-open')?.click()}});
  mountVideoTimelines(document,{api,toast,navigate});

 document.querySelectorAll("[data-report]").forEach(b=>b.onclick=()=>{openModal("举报帖子",'<form id="flag"><input name="reason" required maxlength="250" placeholder="说明问题"><button>提交举报</button></form>');$("#flag").onsubmit=async e=>{e.preventDefault();try{await api("/posts/"+b.dataset.report+"/report",{method:"POST",body:{reason:e.target.reason.value}});modal.close();toast("举报已提交")}catch(e){toast(e.message)}}});
  document.querySelectorAll("[data-copy]").forEach(b=>b.onclick=async()=>{try{await api("/pack/action",{method:"POST",body:{op:"add",value:b.dataset.copy}});await navigate("bench")}catch(e){toast(e.message)}});
  document.querySelectorAll("[data-jump]").forEach(b=>b.onclick=()=>{const v=b.closest("article").querySelector("video");if(v){v.currentTime=Number(b.dataset.jump);v.play().catch(()=>{})}else navigate("library")});
  document
    .querySelectorAll("[data-edit]")
    .forEach(
      (b) =>
        (b.onclick = () =>
          editor(state.posts.find((p) => p.id === Number(b.dataset.edit)))),
    );
  document.querySelectorAll("[data-delete]").forEach(
    (b) =>
      (b.onclick = () =>
        confirmAction(
          "删除动态",
          "删除后，图片、评论和评分将一并删除，无法恢复。",
          async () => {
            await api("/posts/" + b.dataset.delete, { method: "DELETE" });
            if(state.view==="post")await navigate("feed");else await renderView({ silent: true });
            toast("动态已删除");
          },
        )),
  );
  document.querySelectorAll(".star-rater [data-star]").forEach((btn) => {
    btn.onclick = async () => {
      const box = btn.closest(".star-rater");
      const pid = box?.dataset.ratePost;
      const score = Number(btn.dataset.star);
      if (!pid || !score) return;
      const groupBtns = [...box.querySelectorAll("[data-star]")];
      groupBtns.forEach((b) => { b.disabled = true; });
      try {
        const updated = await api("/posts/" + pid + "/rating", { method: "PUT", body: { score } });
        syncPostRatingUI(updated);
        toast(`已给出 ${score} 星评分`);
      } catch (e) {
        toast(e.message);
      } finally {
        groupBtns.forEach((b) => { b.disabled = false; });
      }
    };
  });
  document.querySelectorAll("[data-rate]").forEach(
    (s) =>
      (s.onchange = async () => {
        if (!s.value) return;
        s.disabled = true;
        try {
          const updated = await api("/posts/" + s.dataset.rate + "/rating", {
            method: "PUT",
            body: { score: Number(s.value) },
          });
          syncPostRatingUI(updated);
          toast("评分已保存");
        } catch (e) {
          toast(e.message);
        } finally {
          s.disabled = false;
        }
      }),
  );
  document
    .querySelectorAll("[data-comments]")
    .forEach(
      (b) => (b.onclick = () => showComments(Number(b.dataset.comments))),
    );
  document
    .querySelectorAll("[data-photo]")
    .forEach(
      (img) =>
        (img.onclick = () => openPhotoLightbox(img)),
    );
}
function openPhotoLightbox(clickedImg) {
  const cardEl = clickedImg.closest(".journal-card");
  const list = cardEl ? [...cardEl.querySelectorAll("[data-photo]")].map((el) => el.dataset.photo).filter(Boolean) : [];
  const urls = list.length ? [...new Set(list)] : [clickedImg.dataset.photo];
  let idx = Math.max(0, urls.indexOf(clickedImg.dataset.photo));
  let scale = 1;
  const navMarkup = urls.length > 1
    ? `<button type="button" class="small ghost" id="lb-prev" aria-label="上一张">‹ 上一张</button><span id="lb-idx">${idx + 1} / ${urls.length}</span><button type="button" class="small ghost" id="lb-next" aria-label="下一张">下一张 ›</button>`
    : "";
  openModal(
    "照片预览",
    `<div class="lightbox-bar">${navMarkup}<div class="lightbox-zoom"><button type="button" class="small ghost" id="lb-out" aria-label="缩小">−</button><span id="lb-scale">100%</span><button type="button" class="small ghost" id="lb-in" aria-label="放大">＋</button><button type="button" class="small ghost" id="lb-reset">重置</button></div></div><div class="lightbox-stage" id="lb-stage"><img class="photo-full" id="lb-img" alt="照片预览" src="${esc(urls[idx])}"></div>`,
  );
  const stage = $("#lb-stage"), lbImg = $("#lb-img"), scaleLabel = $("#lb-scale"), idxLabel = $("#lb-idx");
  const applyScale = (next) => {
    scale = Math.min(3.5, Math.max(0.5, next));
    if (lbImg) lbImg.style.transform = `scale(${scale})`;
    if (scaleLabel) scaleLabel.textContent = `${Math.round(scale * 100)}%`;
  };
  const showIdx = (nextIdx) => {
    idx = (nextIdx + urls.length) % urls.length;
    if (lbImg) lbImg.src = urls[idx];
    if (idxLabel) idxLabel.textContent = `${idx + 1} / ${urls.length}`;
    applyScale(1);
  };
  $("#lb-out")?.addEventListener("click", () => applyScale(scale - 0.25));
  $("#lb-in")?.addEventListener("click", () => applyScale(scale + 0.25));
  $("#lb-reset")?.addEventListener("click", () => applyScale(1));
  $("#lb-prev")?.addEventListener("click", () => showIdx(idx - 1));
  $("#lb-next")?.addEventListener("click", () => showIdx(idx + 1));
  lbImg?.addEventListener("dblclick", () => applyScale(scale > 1.05 ? 1 : 2));
  stage?.addEventListener("wheel", (e) => {
    e.preventDefault();
    applyScale(scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
  }, { passive: false });
  const onKey = (e) => {
    if (!modal.open || !lbImg?.isConnected) {
      document.removeEventListener("keydown", onKey);
      return;
    }
    if (urls.length > 1 && e.key === "ArrowLeft") showIdx(idx - 1);
    else if (urls.length > 1 && e.key === "ArrowRight") showIdx(idx + 1);
    else if (e.key === "+" || e.key === "=") applyScale(scale + 0.25);
    else if (e.key === "-") applyScale(scale - 0.25);
  };
  document.addEventListener("keydown", onKey);
  modal.addEventListener("close", () => document.removeEventListener("keydown", onKey), { once: true });
}
function openModal(title, body) {
  modal.innerHTML = `<div class="modal-head"><h2>${esc(title)}</h2><button id="close-modal" aria-label="关闭">×</button></div>${body}`;
  if (!modal.open) modal.showModal();
  $("#close-modal").onclick = () => modal.close();
}
function confirmAction(title, description, action, onDone = null) {
  openModal(
    title,
    `<p class="side-copy">${description}</p><div class="modal-actions"><button class="ghost" id="cancel">取消</button><button class="danger" id="confirm">确认${title}</button></div>`,
  );
  $("#cancel").onclick = () => modal.close();
  $("#confirm").onclick = async () => {
    const b = $("#confirm");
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
async function editor(post = null) {
  let mods;try{mods=await api("/library")}catch(e){toast(e.message);return}
  let media = post ? [...post.media] : [];
  openModal(
    post ? "编辑这条玩法" : "记录新的玩法",
    `<form id="post-form"><label for="post-content">这一刻，想说些什么</label><textarea id="post-content" name="content" rows="5" maxlength="3000" placeholder="分享你的所见、所感、所爱…">${esc(post?.content || "")}</textarea><label for="post-tags">标签</label><input id="post-tags" name="tags" placeholder="使用逗号分隔，最多 5 个，例如：生存,建筑" value="${esc(post?.tags.join(",") || "")}"><label for="post-visibility">谁可以看</label><select id="post-visibility" name="visibility">${Object.entries(
      visibility,
    )
      .map(
        ([k, v]) =>
          `<option value="${k}" ${(post ? post.visibility : (state.user?.default_visibility || "public")) === k ? "selected" : ""}>${v}</option>`,
      )
      .join(
        "",
      )}</select><div id="marker-editor-host"></div>${packEditor(post)}<label for="post-files">图片或视频</label><div id="post-dropzone" class="drop-zone"><input id="post-files" type="file" accept="image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm" multiple><p class="hint">点击选择、拖拽图片/视频到这里，或按 Ctrl+V 粘贴截图（最多 9 个，单个 ≤ 50 MB，支持 MP4 / WebM）</p></div><div id="previews" class="preview-list"></div><p class="hint" id="upload-status"></p><div class="modal-actions"><button type="submit" id="save-post">${post ? "保存修改" : "发布动态"}</button></div></form>`,
  );
  const markerEditor = mountMarkerEditor($("#marker-editor-host"), {
    mods,
    initialMarkers: post ? postMarkers(post) : [],
    getVideoEl: () => $("#previews video"),
    api,
    esc,
    toast,
  });
  const previews = () => {
    $("#previews").innerHTML = media
      .map(
        (m, i) =>
          `<div class="preview">${m.kind === "video" ? `<video src="${mediaSrc(m.url)}" controls></video>` : `<img src="${mediaSrc(m.url)}" alt="待发布图片">`}<button type="button" data-remove="${i}" aria-label="移除媒体">×</button></div>`,
      )
      .join("");
    document.querySelectorAll("[data-remove]").forEach(
      (b) =>
        (b.onclick = () => {
          media.splice(Number(b.dataset.remove), 1);
          previews();
        }),
    );
  };
  previews();
  async function uploadFiles(rawFiles) {
    const files = [...rawFiles];
    if (!files.length) return;
    if (files.length + media.length > 9) {
      toast("最多添加 9 个媒体");
      return;
    }
    $("#save-post").disabled = true;
    try {
      for (const [index, file] of files.entries()) {
        if (file.size > 50 * 1024 * 1024)
          throw new Error("单个文件不能超过 50 MB");
        $("#upload-status").textContent =
          `正在上传 ${index + 1}/${files.length}…`;
        const body = new FormData();
        body.append("file", file, file.name || "paste.png");
        media.push(await api("/media", { method: "POST", body }));
        previews();
      }
      $("#upload-status").textContent = "上传完成";
    } catch (e) {
      toast(e.message);
      $("#upload-status").textContent = "部分文件未上传，请重试";
    } finally {
      $("#save-post").disabled = false;
    }
  }
  $("#post-files").onchange = async (event) => {
    await uploadFiles(event.target.files);
    event.target.value = "";
  };
  const dropzone = $("#post-dropzone");
  if (dropzone) {
    dropzone.ondragenter = dropzone.ondragover = (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    };
    dropzone.ondragleave = (e) => {
      if (!dropzone.contains(e.relatedTarget)) dropzone.classList.remove("is-dragover");
    };
    dropzone.ondrop = async (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      const files = [...(e.dataTransfer?.files || [])].filter((f) => /^(image\/(jpeg|png|webp|gif)|video\/(mp4|webm))$/i.test(f.type) || /\.(jpe?g|png|webp|gif|mp4|webm)$/i.test(f.name));
      if (!files.length) {
        toast("请拖入 JPG / PNG / WebP / GIF 图片或 MP4 / WebM 视频");
        return;
      }
      await uploadFiles(files);
    };
  }
  const onPaste = async (e) => {
    if (!modal.open || !$("#post-form")?.isConnected) {
      document.removeEventListener("paste", onPaste);
      return;
    }
    const items = [...(e.clipboardData?.items || [])];
    const imgs = items.filter((it) => it.type.startsWith("image/")).map((it) => it.getAsFile()).filter(Boolean);
    if (!imgs.length) return;
    e.preventDefault();
    await uploadFiles(imgs);
  };
  document.addEventListener("paste", onPaste);
  modal.addEventListener("close", () => document.removeEventListener("paste", onPaste), { once: true });
  $("#post-form").onsubmit = async (event) => {
    event.preventDefault();
    const b = $("#save-post");
    b.disabled = true;
    try {
      const values = Object.fromEntries(new FormData(event.target));
      const markers = markerEditor.getMarkers();
      await api("/posts" + (post ? "/" + post.id : ""), {
        method: post ? "PUT" : "POST",
        body: {
          content: values.content,
          attach_pack: values.attach_pack === 'on',
          mod_slug: markers[0]?.mod_slug || "",
          effect_second: markers[0]?.second || 0,
          mod_markers: markers,
          tags: values.tags
            .split(/[,，]/)
            .map((x) => x.trim())
            .filter(Boolean),
          visibility: values.visibility,
          media_ids: media.map((m) => m.id),
        },
      });
      modal.close();
      state.page = 1;
      await renderView({ silent: true });
      toast(post ? "修改已保存" : "新的玩法已发布");
    } catch (e) {
      toast(e.message);
    } finally {
      b.disabled = false;
    }
  };
}
async function showComments(id) {
  try {
    const [post, comments] = await Promise.all([
      api("/posts/" + id),
      api("/posts/" + id + "/comments"),
    ]);
    state.reply = null;
    openModal(
      "评论与交流",
      `<div id="comments-list">${comments.length ? comments.map((c) => `<div class="comment"><strong>${esc(c.nickname)}</strong> <small>${date(c.created_at)}</small>${c.parent_id ? `<small> · 回复 ${esc(comments.find((x) => x.id === c.parent_id)?.nickname || "评论")}</small>` : ""}<p>${esc(c.content)}</p><button data-reply="${c.id}" data-name="${esc(c.nickname)}">回复</button>${state.user.id === c.user_id || state.user.id === post.user_id || state.user.role === "admin" ? `<button data-delete-comment="${c.id}">删除</button>` : ""}</div>`).join("") : '<p class="muted">还没有评论，来聊聊吧。</p>'}</div><form id="comment-form"><label id="reply-label" for="comment-content">写下你的评论</label><textarea id="comment-content" maxlength="500" rows="3" required placeholder="友善交流，让分享更有温度"></textarea><div class="modal-actions"><button type="button" class="ghost" id="cancel-reply">取消回复</button><button type="submit">发送评论</button></div></form>`,
    );
    document.querySelectorAll("[data-reply]").forEach(
      (b) =>
        (b.onclick = () => {
          state.reply = Number(b.dataset.reply);
          $("#reply-label").textContent = "回复 " + b.dataset.name;
          $("#comment-content").focus();
        }),
    );
    $("#cancel-reply").onclick = () => {
      state.reply = null;
      $("#reply-label").textContent = "写下你的评论";
    };
    document.querySelectorAll("[data-delete-comment]").forEach(
      (b) =>
        (b.onclick = () =>
          confirmAction("删除评论", "该评论及其回复将被删除。", async () => {
            await api("/comments/" + b.dataset.deleteComment, {
              method: "DELETE",
            });
            await renderView({ silent: true });
          }, () => showComments(id))),
    );
    $("#comment-form").onsubmit = async (event) => {
      event.preventDefault();
      const button = $("button[type=submit]", event.target);
      button.disabled = true;
      try {
        await api("/posts/" + id + "/comments", {
          method: "POST",
          body: {
            content: $("#comment-content").value,
            parent_id: state.reply,
          },
        });
        await renderView({ silent: true });
        await showComments(id);
      } catch (e) {
        toast(e.message);
      } finally {
        button.disabled = false;
      }
    };
  } catch (e) {
    toast(e.message);
  }
}
async function friendsView() {
  const [list, rooms, threads] = await Promise.all([
    api("/friends"),
    api("/rooms").catch(() => []),
    api("/chat/threads").catch(() => []),
  ]);
  const unreadByUid = Object.fromEntries((threads || []).map((t) => [t.user.id, t.unread]));
  $("#content").innerHTML =
    head("好友", "", '<button type="button" data-view="coop">🌐 联机大厅</button> <button id="new-room">＋ 创建群聊</button>') +
    (rooms.length
      ? `<section class="panel"><h3>我的群聊 · ${rooms.length}</h3><div class="room-list">${rooms
          .map(
            (r) =>
              `<button class="room-chip" data-room="${r.id}" data-name="${esc(r.name)}">${esc(r.name)}<small>${r.members.length} 人${r.unread ? ` · ${r.unread} 条未读` : ''}</small></button>`,
          )
          .join("")}</div></section>`
      : "") +
    `<div class="split"><div class="panel"><h3>好友与申请</h3>${list.length ? list.map((f) => `<div class="friend"><a class="friend-avatar-link" href="#player/${f.other_id}" aria-label="查看${esc(f.nickname)}的主页"><img class="avatar avatar-pic" src="${esc(avatarUrl(f.other_id))}" alt=""></a><div class="info"><a class="author-link" href="#player/${f.other_id}"><strong>${esc(f.nickname)}</strong></a><small>@${esc(f.username)} · ${f.status === "accepted" ? "已成为好友" : f.requester === state.user.id ? "等待对方确认" : "请求添加你为好友"}</small></div>${f.status === "pending" && f.receiver === state.user.id ? `<button class="small" data-accept="${f.id}">接受</button>` : ""}${f.status === "accepted" ? `<button class="small" data-chat="${f.other_id}" data-nickname="${esc(f.nickname)}">聊天${unreadByUid[f.other_id] ? `<span class="unread-dot">${unreadByUid[f.other_id]}</span>` : ""}</button>` : ""}<button class="small ghost" data-remove-friend="${f.id}">${f.status === "accepted" ? "移除" : f.receiver === state.user.id ? "拒绝" : "取消"}</button></div>`).join("") : '<p class="muted">还没有好友，试试搜索用户名。</p>'}</div><div class="panel"><h3>发现朋友</h3><form id="find-friend" class="filter"><input name="q" placeholder="搜索昵称或用户名" aria-label="搜索好友"><button>搜索</button></form><div id="friend-results"><p class="hint">演示账号：alice、bob、carol。</p></div></div></div>`;
  document.querySelectorAll("[data-accept]").forEach(
    (b) =>
      (b.onclick = async () => {
        try {
          await api("/friends/" + b.dataset.accept, {
            method: "PUT",
            body: { action: "accept" },
          });
          await renderView({ silent: true });
          toast("已成为好友");
        } catch (e) {
          toast(e.message);
        }
      }),
  );
  document.querySelectorAll("[data-remove-friend]").forEach(
    (b) =>
      (b.onclick = () =>
        confirmAction(
          "移除关系",
          "取消申请或移除好友后，可以重新发起申请。",
          async () => {
            await api("/friends/" + b.dataset.removeFriend, {
              method: "DELETE",
            });
            await renderView({ silent: true });
          },
        )),
  );
  document.querySelectorAll("[data-chat]").forEach(
    (b) => (b.onclick = () => openChat(b.dataset.chat, b.dataset.nickname)),
  );
  $("#new-room").onclick = () => openCreateRoom(() => renderView({ silent: true }));
  document.querySelectorAll("[data-room]").forEach(
    (b) => (b.onclick = () => openRoom(b.dataset.room, b.dataset.name)),
  );
  $("#find-friend").onsubmit = async (event) => {
    event.preventDefault();
    try {
      const result = await api(
        "/users/search?" + new URLSearchParams(new FormData(event.target)),
      );
      $("#friend-results").innerHTML = result.length
        ? result
            .map(
              (u) =>
                `<div class="friend"><a class="friend-avatar-link" href="#player/${u.id}" aria-label="查看${esc(u.nickname)}的主页"><img class="avatar avatar-pic" src="${esc(avatarUrl(u.id))}" alt=""></a><div class="info"><a class="author-link" href="#player/${u.id}"><strong>${esc(u.nickname)}</strong></a><small>@${esc(u.username)}</small></div><button class="small" data-add-friend="${u.id}">添加好友</button></div>`,
            )
            .join("")
        : '<p class="muted">没有找到匹配的用户</p>';
      document.querySelectorAll("[data-add-friend]").forEach(
        (b) =>
          (b.onclick = async () => {
            try {
              await api("/friends", {
                method: "POST",
                body: { user_id: Number(b.dataset.addFriend) },
              });
              toast("申请已发送");
              await renderView({ silent: true });
            } catch (e) {
              toast(e.message);
            }
          }),
      );
    } catch (e) {
      toast(e.message);
    }
  };
}
async function dashboardView() {
  const s = await api("/admin/stats");
  const max = Math.max(1, ...s.trend.flatMap((x) => [x.posts, x.users]));
  const bars = s.trend
    .map((x, i) => {
      const left = 40 + i * 70;
      return `<rect x="${left}" y="${170 - (x.posts / max) * 130}" width="16" height="${(x.posts / max) * 130}" rx="3" fill="#6e9c7c"><title>${x.date} 新增动态 ${x.posts}</title></rect><rect x="${left + 20}" y="${170 - (x.users / max) * 130}" width="16" height="${(x.users / max) * 130}" rx="3" fill="#d6be8c"><title>${x.date} 新增用户 ${x.users}</title></rect><text x="${left + 17}" y="195" text-anchor="middle">${x.date.slice(5)}</text><text x="${left + 8}" y="${162 - (x.posts / max) * 130}" text-anchor="middle">${x.posts}</text>`;
    })
    .join("");
  const labels = { text: "文字动态", image: "图片动态", video: "视频动态" };
  $("#content").innerHTML =
    head(
      "社区运营概览",
      "了解社区的使用情况，让管理更有依据。",
      '<button class="outline" id="refresh-stats">↻　刷新数据</button>',
    ) +
    `<div class="stats">${[
      ["用户总数", s.counts.users, "包含管理员账号"],
      ["动态总数", s.counts.posts, `已下架 ${s.counts.hidden} 条`],
      ["近 7 日活跃用户", s.counts.active_7d, "近 7 日访问 API 的普通用户"],
      [
        "互动总数",
        s.counts.comments + s.counts.ratings,
        `${s.counts.comments} 条评论 / ${s.counts.ratings} 个评分`,
      ],
    ]
      .map(
        ([a, b, c]) =>
          `<div class="stat"><small>${a}</small><strong>${b}</strong><span>${c}</span></div>`,
      )
      .join(
        "",
      )}</div><div class="charts"><section class="panel"><div class="side-title"><h3>社区增长趋势</h3><small>最近 7 天 · 北京时间</small></div><div class="legend"><span><b style="background:#6e9c7c"></b>新增动态</span><span><b style="background:#d6be8c"></b>新增用户</span></div><svg class="chart" role="img" aria-label="最近七天新增动态与用户柱状图" viewBox="0 0 550 210"><path d="M25 170H535 M25 105H535 M25 40H535" stroke="#edf1e8"/>${bars}</svg></section><section class="panel"><div class="side-title"><h3>内容构成</h3><small>按动态计数</small></div>${[
      "image",
      "text",
      "video",
    ]
      .map((kind, i) => {
        const count = s.kinds.find((x) => x.kind === kind)?.count || 0;
        return `<div class="bar-row"><span>${labels[kind]}</span><div class="bar"><i style="width:${(count / Math.max(1, s.counts.posts)) * 100}%;background:${["#6f997a", "#cfb784", "#97b7ba"][i]}"></i></div><strong>${count}</strong></div>`;
      })
      .join(
        "",
      )}<p class="hint">包含视频的混合动态计为视频；其余有图片的计为图片。</p></section></div><section class="panel"><div class="side-title"><h3>大家正在分享</h3><small>热门标签 TOP 8</small></div>${s.tags.length ? s.tags.map((t) => `<div class="bar-row"><span># ${esc(t.name)}</span><div class="bar"><i style="width:${(t.count / Math.max(...s.tags.map((t) => t.count))) * 100}%"></i></div><small>${t.count} 条动态</small></div>`).join("") : '<p class="muted">暂无标签数据</p>'}</section>`;
  $("#refresh-stats").onclick = renderView;
  bindTiltCards($("#content"), ".stat", 3.5);
}
async function manageView() {
  const result = await api(
    "/posts?" + query({ ...state.filters, page: state.page }),
  );
  state.posts = result.items;
  $("#content").innerHTML =
    head("内容管理", "查询、查看和管理社区中的所有动态。") +
    filterBar() +
    `<div class="table-wrap"><table><thead><tr><th>动态 / 发布者</th><th>类型</th><th>发布时间</th><th>状态</th><th>操作</th></tr></thead><tbody>${result.items.map((p) => `<tr><td><div class="clip">${esc(p.content || "媒体动态")}</div><small>${esc(p.nickname)} · #${p.id}</small></td><td>${p.media.some((m) => m.kind === "video") ? "视频" : p.media.length ? "图片" : "文字"}</td><td>${date(p.created_at)}</td><td><span class="badge">${p.hidden ? "已下架" : visibility[p.visibility]}</span></td><td><div class="actions"><button class="small ghost" data-detail="${p.id}">查看</button><button class="small ghost" data-toggle-post="${p.id}" data-hidden="${p.hidden}">${p.hidden ? "恢复" : "下架"}</button><button class="small danger" data-delete="${p.id}">删除</button></div></td></tr>`).join("") || '<tr><td colspan="5">暂无符合条件的动态</td></tr>'}</tbody></table></div>${pager(result.total)}`;
  bindFilter();
  bindPager();
  bindPosts();
  document.querySelectorAll("[data-detail]").forEach(
    (b) =>
      (b.onclick = () => {
        openModal(
          "动态详情",
          card(state.posts.find((p) => p.id === Number(b.dataset.detail))),
        );
        bindPosts();
      }),
  );
  document.querySelectorAll("[data-toggle-post]").forEach(
    (b) =>
      (b.onclick = async () => {
        try {
          await api("/admin/posts/" + b.dataset.togglePost + "/status", {
            method: "PUT",
            body: { enabled: b.dataset.hidden === "1" },
          });
          await renderView();
          toast("内容状态已更新");
        } catch (e) {
          toast(e.message);
        }
      }),
  );
}
async function usersView() {
  const result = await api(
    "/admin/users?" +
      new URLSearchParams({ q: state.filters.q || "", page: state.page }),
  );
  $("#content").innerHTML =
    head("用户管理", "查看用户状态，维护有序的社区环境。") +
    `<form id="user-filter" class="filter"><input name="q" placeholder="搜索用户名或昵称" aria-label="搜索用户" value="${esc(state.filters.q || "")}"><button>搜索</button></form><div class="table-wrap"><table><thead><tr><th>用户</th><th>角色</th><th>注册时间</th><th>最近活跃</th><th>状态</th><th>操作</th></tr></thead><tbody>${result.items.map((u) => `<tr><td>${esc(u.nickname)}<br><small>@${esc(u.username)}</small></td><td>${u.role === "admin" ? "管理员" : "普通用户"}</td><td>${date(u.created_at)}</td><td>${date(u.last_active)}</td><td><span class="badge">${u.disabled ? "已停用" : "正常"}</span></td><td>${u.role === "admin" ? "<small>受保护账号</small>" : `<div class="actions"><button class="small ghost" data-toggle-user="${u.id}" data-disabled="${u.disabled}">${u.disabled ? "启用" : "停用"}</button><button class="small danger" data-delete-user="${u.id}">删除</button></div>`}</td></tr>`).join("") || '<tr><td colspan="6">未找到用户</td></tr>'}</tbody></table></div>${pager(result.total, 20)}`;
  bindPager();
  $("#user-filter").onsubmit = (e) => {
    e.preventDefault();
    state.filters = Object.fromEntries(new FormData(e.target));
    state.page = 1;
    renderView();
  };
  document.querySelectorAll("[data-toggle-user]").forEach(
    (b) =>
      (b.onclick = async () => {
        try {
          await api("/admin/users/" + b.dataset.toggleUser + "/status", {
            method: "PUT",
            body: { enabled: b.dataset.disabled === "1" },
          });
          await renderView();
          toast("用户状态已更新");
        } catch (e) {
          toast(e.message);
        }
      }),
  );
  document.querySelectorAll("[data-delete-user]").forEach(
    (b) =>
      (b.onclick = () =>
        confirmAction(
          "删除用户",
          "该用户的动态、媒体、评论、评分和好友关系将一并删除，无法恢复。",
          async () => {
            await api("/admin/users/" + b.dataset.deleteUser, {
              method: "DELETE",
            });
            await renderView();
            toast("用户已删除");
          },
        )),
  );
}
async function wordsView() {
  const words = await api("/admin/words");
  $("#content").innerHTML =
    head(
      "让交流，多一份善意",
      "发布与编辑动态、标签、评论和注册昵称时自动替换敏感词。",
    ) +
    `<div class="panel"><form id="word-form" class="filter"><input name="word" maxlength="30" required placeholder="输入要过滤的词语" aria-label="新增敏感词"><button>添加词语</button></form><div class="tag-cloud">${words.map((w) => `<button class="tag" data-word="${esc(w)}">${esc(w)}　×</button>`).join("")}</div><p class="hint">点击词语可删除。词库更新对后续提交生效，历史内容需管理员另行下架或删除。此功能采用精确词匹配，不包含图像、语音或语义审核。</p></div>`;
  $("#word-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/admin/words", {
        method: "POST",
        body: Object.fromEntries(new FormData(e.target)),
      });
      await renderView();
      toast("词语已添加");
    } catch (e) {
      toast(e.message);
    }
  };
  document.querySelectorAll("[data-word]").forEach(
    (b) =>
      (b.onclick = () =>
        confirmAction(
          "删除词语",
          "删除后，后续提交不再过滤此词。",
          async () => {
            await api(
              "/admin/words?word=" + encodeURIComponent(b.dataset.word),
              { method: "DELETE" },
            );
            await renderView();
          },
        )),
  );
}
async function auditView() {
  const logs = await api("/admin/audit");
  const labels = {
    delete_post: "删除动态",
    hide_post: "下架动态",
    restore_post: "恢复动态",
    delete_user: "删除用户",
    disable_user: "停用用户",
    enable_user: "启用用户",
    add_word: "新增敏感词",
    delete_word: "删除敏感词",
  };
  $("#content").innerHTML =
    head("操作日志", "记录最近 100 次管理操作，方便追溯。") +
    `<div class="table-wrap"><table><thead><tr><th>时间</th><th>操作者</th><th>操作</th><th>目标</th></tr></thead><tbody>${logs.map((l) => `<tr><td>${date(l.created_at)}</td><td>${esc(l.actor)}</td><td>${labels[l.action] || esc(l.action)}</td><td>${esc(l.target)}</td></tr>`).join("") || '<tr><td colspan="4">暂无操作记录</td></tr>'}</tbody></table></div>`;
}
// Renderers share the community shell, authenticated API client and modal.
async function resourceNotes(v, onBookmarkChange){
 let n=await api('/library/'+v.slug+'/notes');openModal(v.title+' · 实测记录',`<p>Java 1.20.1 / Fabric · ${esc(v.version)}</p><button id="star" class="ghost">${n.saved?'取消收藏':'收藏资源'}</button>${n.changed?'<p>收藏的版本已经更新</p>':''}<div>${n.notes.map(x=>`<p><b>${esc(x.nickname)} · ${esc(x.result)}</b> <small>${esc(x.version)}</small><br>${esc(x.note)}</p>`).join('')||'<p class="hint">还没有玩家提交实测。运行成功与否由玩家记录，星级评分单独统计。</p>'}</div><form id="field"><select name="result"><option>成功</option><option>异常</option><option>未启动</option></select><input name="note" required maxlength="400" placeholder="写下运行环境和实际表现"><button>保存我的实测</button></form>`);

 $('#star').onclick=async()=>{try{const res=await api('/library/'+v.slug+'/bookmark',{method:'PUT'});onBookmarkChange?.(v.slug,res.saved);await resourceNotes(v,onBookmarkChange)}catch(e){toast(e.message)}};$('#field').onsubmit=async e=>{e.preventDefault();try{await api('/library/'+v.slug+'/notes',{method:'POST',body:{version:v.version,...Object.fromEntries(new FormData(e.target))}});await resourceNotes(v,onBookmarkChange)}catch(e){toast(e.message)}}}

async function reportsView(){const rows=await api('/admin/reports');$('#content').innerHTML=head('举报处理','核对被举报的原帖与理由，再决定是否下架。')+rows.map(r=>`<section class="panel"><b>${esc(r.nickname)} · ${r.done?'已处理':'待处理'}</b><p>举报：${esc(r.reason)}</p><p>原帖 #${r.pid}：${esc(r.content)}</p>${r.done?'':`<button data-dismiss="${r.id}">处理完毕</button> <button class="ghost" data-hide="${r.pid}">下架原帖</button>`}</section>`).join('');if(!rows.length)$('#content').insertAdjacentHTML('beforeend','<div class="empty">暂无举报</div>');document.querySelectorAll('[data-dismiss]').forEach(b=>b.onclick=async()=>{try{await api('/admin/reports/'+b.dataset.dismiss+'/close',{method:'POST'});await reportsView()}catch(e){toast(e.message)}});document.querySelectorAll('[data-hide]').forEach(b=>b.onclick=()=>confirmAction('下架原帖','其他玩家将不能再看到这条内容。',async()=>{await api('/admin/posts/'+b.dataset.hide+'/status',{method:'PUT',body:{enabled:false}});await reportsView()}))}

const alias={sodium:'性能优化',jei:'配方查询',appleskin:'食物信息','fabric-api':'基础依赖',fallingtree:'连锁伐木'};
function asset(path){return path?.startsWith('/static/images/')||path?.startsWith('https://cdn.modrinth.com/')?esc(path):'';}
function fmtDownloads(n){const v=Number(n||0);if(v>=1e8)return (v/1e8).toFixed(1)+' 亿次下载';if(v>=1e4)return (v/1e4).toFixed(1)+' 万次下载';return v+' 次下载';}
async function libraryView(initialTab='discover'){

 const [packData,bmList,shaderBookmarks]=await Promise.all([api('/pack'),api('/bookmarks'),api('/shaders/bookmarks')]);
 let draftMods=new Set(packData.mods||[]);
 let savedSet=new Set(bmList||[]), shaderSaved=new Map((shaderBookmarks||[]).map(x=>[x.id,x])), shaderSelected=new Set(Object.values(packData.shader_pins||{}).map(x=>x.project_id).filter(Boolean));
 let activeTab=initialTab,activeCat='',currentQuery='',reqSeq=0, page=0, total=0;
 const categories=[['','🔥 热门'],['optimization','⚡ 性能优化'],['adventure','🧭 探索地图'],['utility','🛠️ 实用工具'],['decoration','✨ 画质外观']];

 $('#content').innerHTML=head('资源库','直连 Modrinth 云端（适配 Java 1.20.1 / Fabric），搜到即可一键加入草稿并自动补齐前置依赖。','<button class="small ghost" id="conflict-map">冲突图</button>')
  +`<div class="lib-tabs-row"><nav aria-label="发现资源分区" class="friends-sections"><button type="button" data-lib-tab="discover" aria-current="page">🧩 Mod</button><button type="button" data-lib-tab="shaders">🌈 光影包</button><button type="button" data-lib-tab="saved">⭐ 我的收藏 (${savedSet.size})</button></nav></div>`
  +`<div id="discover-controls"><form id="online-search-form" class="lib-toolbar"><input id="findmod" placeholder="直接搜索全网 Mod（如 zoomify、小地图、光影…），回车即搜"><button type="submit" id="search-online">搜索</button><button type="button" class="small ghost" id="reset-search" hidden>恢复热门</button></form><div class="cat-pills">${categories.map(([k,label])=>`<button type="button" data-cat="${k}" class="${k===''?'active':''}">${label}</button>`).join('')}</div></div>`
  +`<div id="mod-area"><div id="online-banner" class="online-banner">正在连接 Modrinth 云端…</div><div id="resource-grid"></div></div><div id="shader-area" hidden></div><div class="shader-pagination" id="mod-pagination"><button type="button" class="small ghost" id="mod-prev">上一页</button><span id="mod-page"></span><button type="button" class="small ghost" id="mod-next">下一页</button></div>`;

 const syncTabUI=()=>{
  const savedBtn=$('[data-lib-tab="saved"]');
  if(savedBtn)savedBtn.textContent=`⭐ 我的收藏 (${savedSet.size+shaderSaved.size})`;
  document.querySelectorAll('[data-lib-tab]').forEach(btn=>{
   if(btn.dataset.libTab===activeTab)btn.setAttribute('aria-current','page');
   else btn.removeAttribute('aria-current');
  });
  $('#discover-controls').hidden=activeTab!=='discover'; $('#mod-pagination').hidden=activeTab!=='discover'; $('#mod-area').hidden=activeTab==='shaders'; $('#shader-area').hidden=activeTab!=='shaders';
 };
 const syncDraftButtons=()=>{
  document.querySelectorAll('[data-quick-add]').forEach(b=>{
   const inDraft=draftMods.has(b.dataset.quickAdd);
   b.disabled=inDraft;
   b.textContent=inDraft?'已在草稿 ✓':'＋ 加入草稿';
  });
 };
 const bindQuickAdd=()=>{

  document.querySelectorAll('[data-quick-add]').forEach(b=>b.onclick=async()=>{
   const slug=b.dataset.quickAdd,orig=b.textContent;
   b.disabled=true;b.textContent='解析依赖中…';
   try{
    const out=await api('/library/quick-add',{method:'POST',body:{slug}});
    draftMods=new Set(out.mods||[...draftMods,slug]);
    syncDraftButtons();
    toast(out.auto_deps?.length?`已加入 ${out.added}（自动补齐依赖：${out.auto_deps.join('、')}）`:out.last);
   }catch(e){b.disabled=false;b.textContent=orig;toast(e.message)}
  });
 };
 const bindPreview=(items=[])=>{
  document.querySelectorAll('[data-preview]').forEach((card)=>{
   const open=()=>{
    const slug=card.dataset.preview;
    const item=items.find(x=>x.slug===slug);
    if(item){try{sessionStorage.setItem('atlas-mod-preview:'+slug,JSON.stringify(item))}catch{}}
    location.hash='mod/'+encodeURIComponent(slug);
   };
   card.addEventListener('click',(event)=>{
    if(event.target.closest('button,a'))return;
    open();
   });
   card.addEventListener('keydown',(event)=>{
    if(event.key==='Enter'||event.key===' '){event.preventDefault();open()}
   });
  });
 };

 const bindCloudBookmarks=()=>{
  document.querySelectorAll('[data-bm]').forEach(b=>b.onclick=async()=>{
   const slug=b.dataset.bm,was=savedSet.has(slug);
   b.disabled=true;b.textContent='保存中…';
   try{
    const out=await api('/library/'+encodeURIComponent(slug)+'/bookmark',{method:'PUT'});
    if(out.saved)savedSet.add(slug);else savedSet.delete(slug);
    b.classList.toggle('btn-saved',out.saved);
    b.textContent=out.saved?'★ 已收藏':'☆ 收藏';
    syncTabUI();
    toast(out.saved?'已加入「我的收藏」':'已取消收藏');
   }catch(e){
    b.classList.toggle('btn-saved',was);
    b.textContent=was?'★ 已收藏':'☆ 收藏';
    toast(e.message);
   }finally{b.disabled=false;}
  });

 };

 const loadDiscover=async(q='',cat=activeCat)=>{
  const mySeq=++reqSeq;
  currentQuery=q.trim();activeCat=cat;
  $('#reset-search').hidden=!currentQuery;
  document.querySelectorAll('[data-cat]').forEach(btn=>btn.classList.toggle('active',btn.dataset.cat===activeCat));
  const searchBtn=$('#search-online');searchBtn.disabled=true;
  $('#online-banner').innerHTML=currentQuery?`<span>🌐 正在全网搜索：<b>${esc(currentQuery)}</b>…</span>`:'<span>🌐 正在加载 Modrinth 云端热门 Mod（适配 1.20.1 / Fabric）…</span>';
  try{
   const res=await api('/library/search?'+query({q:currentQuery,category:activeCat,limit:12,offset:page*12}));
   if(mySeq!==reqSeq||activeTab!=='discover'||!$('#resource-grid'))return;
   total=Number(res.total_hits||0); $('#mod-page').textContent=`第 ${page+1} 页 · 共 ${Math.max(1,Math.ceil(total/12))} 页`; $('#mod-prev').disabled=page===0; $('#mod-next').disabled=(page+1)*12>=total;
   if(res.mode==='discover'){
    const totalTxt=Number(res.total_hits||0).toLocaleString('zh-CN');
    $('#online-banner').innerHTML=`<span>🌐 已直连 Modrinth 云端 · 共 <b>${esc(totalTxt)}</b> 个适配 1.20.1 / Fabric 的客户端 Mod</span><small>点「＋ 加入草稿」自动补齐缺失前置依赖</small>`;
   }else{
    const tip=res.translated&&res.translated!==res.query?`（已匹配英文词 ${esc(res.translated)}）`:'';
    $('#online-banner').innerHTML=`<span>🌐 全网搜索：<b>${esc(res.query)}</b>${tip} · 找到 <b>${res.items.length}</b> 个适配 1.20.1 / Fabric 的 Mod</span><small>点「＋ 加入草稿」自动补齐缺失前置依赖</small>`;
   }
   $('#resource-grid').innerHTML=res.items.map(x=>{
    const inDraft=draftMods.has(x.slug),isSaved=savedSet.has(x.slug);
    return `<article class="resource" data-preview="${esc(x.slug)}" tabindex="0" role="button" aria-label="预览 ${esc(x.title)} 功能"><img src="${asset(x.icon)||'/static/images/fabric-api.jpg'}" alt=""><small class="res-meta"><span class="badge-online">MODRINTH · 1.20.1</span> · ${fmtDownloads(x.downloads)}</small><h3>${esc(x.title)}</h3><p title="${esc(x.description||'')}">${esc(x.description||'适配 Minecraft 1.20.1 / Fabric 的客户端模组')}</p><div><a href="${esc(x.source)}" target="_blank" rel="noopener">Modrinth ↗</a> <button type="button" class="small ghost ${isSaved?'btn-saved':''}" data-bm="${esc(x.slug)}">${isSaved?'★ 已收藏':'☆ 收藏'}</button> <button type="button" class="small" data-quick-add="${esc(x.slug)}" ${inDraft?'disabled':''}>${inDraft?'已在草稿 ✓':'＋ 加入草稿'}</button></div></article>`;
   }).join('')||'<div class="empty">Modrinth 暂无适配 1.20.1 / Fabric 的匹配结果，换个关键词或切换分类试试。</div>';
   bindCloudBookmarks();bindQuickAdd();bindPreview(res.items);bindTiltCards($('#resource-grid'),'.resource',4.5);
  }catch(err){
   if(mySeq!==reqSeq||activeTab!=='discover'||!$('#resource-grid'))return;
   try{
    $('#mod-prev').disabled=true; $('#mod-next').disabled=true; $('#mod-page').textContent='离线资源';
    const fallback=await api('/library');
    if(mySeq!==reqSeq||activeTab!=='discover'||!$('#resource-grid'))return;
    const rows=currentQuery?fallback.filter(x=>[x.title,x.slug,alias[x.slug],x.description].join(' ').toLowerCase().includes(currentQuery.toLowerCase())):fallback;
    $('#online-banner').innerHTML=`<span>⚠️ 当前离线或云端暂不可用，正在展示已保存的 Mod</span><small>${esc(err.message)}</small>`;
    $('#resource-grid').innerHTML=rows.map(x=>{
     const inDraft=draftMods.has(x.slug),isSaved=savedSet.has(x.slug);
     return `<article class="resource" data-preview="${esc(x.slug)}" tabindex="0" role="button" aria-label="预览 ${esc(x.title)} 功能"><img src="${asset(x.icon)||'/static/images/fabric-api.jpg'}" alt=""><small>FABRIC · 1.20.1 · ${esc(x.version)}</small><h3>${esc(x.title)}</h3><p>${esc(alias[x.slug]||x.description)}</p><div><a href="${esc(x.source)}" target="_blank" rel="noopener">来源 ↗</a> <button type="button" class="small ghost ${isSaved?'btn-saved':''}" data-bm="${esc(x.slug)}">${isSaved?'★ 已收藏':'☆ 收藏'}</button> <button type="button" class="small" data-quick-add="${esc(x.slug)}" ${inDraft?'disabled':''}>${inDraft?'已在草稿 ✓':'＋ 加入草稿'}</button></div></article>`;
    }).join('')||'<div class="empty">离线状态下没有匹配项目。</div>';
    bindCloudBookmarks();bindQuickAdd();bindPreview(rows);bindTiltCards($('#resource-grid'),'.resource',4.5);
   }catch{
    $('#online-banner').textContent=err.message;$('#resource-grid').innerHTML='';
   }
  }finally{if(searchBtn)searchBtn.disabled=false;}
 };

 const toggleShader=async(id,button)=>{
  button.disabled=true;
  try{
   const out=await api('/shaders/bookmarks/'+encodeURIComponent(id),{method:'PUT'});
   if(out.saved)shaderSaved.set(id,out.item);else shaderSaved.delete(id);
   syncTabUI();
   if(activeTab==='saved')await loadSaved();
   else {button.classList.toggle('btn-saved',out.saved);button.textContent=out.saved?'★ 已收藏':'☆ 收藏';}
   toast(out.saved?'光影已加入收藏':'已取消收藏');
  }catch(e){toast(e.message)}finally{button.disabled=false}
 };
 const addShader=async(id,button)=>{
  button.disabled=true;button.textContent='解析前置中…';
  try{const current=await api('/pack/shaders');const out=await api('/pack/shaders',{method:'POST',body:{slugs:current.shaders||[],project_id:id}});shaderSelected.add(id);button.textContent='已在草稿 ✓';toast('光影已加入草稿，Iris 及所需前置已检查');}
  catch(e){button.disabled=false;button.textContent='＋ 加入草稿';toast(e.message)}
 };
 const loadShaders=()=>renderShaderLibrary({api,toast,container:$('#shader-area'),savedIds:new Set(shaderSaved.keys()),selectedIds:shaderSelected,onBookmark:toggleShader,onAdd:addShader});
 const loadSaved=async()=>{
  const mySeq=++reqSeq;
  $('#online-banner').innerHTML='<span>⭐ 正在加载你的收藏清单…</span>';
  const [ids,allItems,curPack,shaderItems]=await Promise.all([api('/bookmarks'),api('/library'),api('/pack'),api('/shaders/bookmarks')]);
  if(mySeq!==reqSeq||activeTab!=='saved'||!$('#resource-grid'))return;
  savedSet=new Set(ids||[]);shaderSaved=new Map((shaderItems||[]).map(x=>[x.id,x]));draftMods=new Set(curPack.mods||[]);syncTabUI();
  const rows=allItems.filter(x=>savedSet.has(x.slug));
  $('#online-banner').innerHTML=`<span>⭐ 我的收藏 · 共 <b>${rows.length+shaderSaved.size}</b> 个收藏资源</span><small>只保留你手动收藏的玩法，不混入系统自动补齐的依赖库</small>`;
  $('#resource-grid').innerHTML=rows.map(x=>{
   const inDraft=draftMods.has(x.slug);
   return `<article class="resource" data-preview="${esc(x.slug)}" tabindex="0" role="button" aria-label="预览 ${esc(x.title)} 功能"><img src="${asset(x.icon)||'/static/images/fabric-api.jpg'}" alt=""><small>FABRIC · 1.20.1 · ${esc(x.version)}</small><h3>${esc(x.title)}</h3><p title="${esc(x.description||'')}">${esc(alias[x.slug]||x.description)}</p><div><a href="${esc(x.source)}" target="_blank" rel="noopener">来源 ↗</a> <button type="button" class="small ghost" data-notes="${esc(x.slug)}">实测记录</button> <button type="button" class="small ghost btn-saved" data-unbm="${esc(x.slug)}">★ 取消收藏</button> <button type="button" class="small" data-quick-add="${esc(x.slug)}" ${inDraft?'disabled':''}>${inDraft?'已在草稿 ✓':'＋ 加入草稿'}</button></div></article>`;
  }).join('')+[...shaderSaved.values()].map(item=>shaderCard(item,true,shaderSelected.has(item.id))).join('')||'<div class="empty">还没有收藏的资源。</div>';
  document.querySelectorAll('[data-shader-bookmark]').forEach(b=>b.onclick=()=>toggleShader(b.dataset.shaderBookmark,b));
  document.querySelectorAll('[data-shader-add]').forEach(b=>b.onclick=()=>addShader(b.dataset.shaderAdd,b));
  document.querySelectorAll('[data-notes]').forEach(b=>b.onclick=()=>{
   const item=rows.find(x=>x.slug===b.dataset.notes);
   if(item)resourceNotes(item,(slug,isSaved)=>{if(isSaved)savedSet.add(slug);else savedSet.delete(slug);syncTabUI();if(activeTab==='saved')loadSaved();}).catch(e=>toast(e.message));
  });
  document.querySelectorAll('[data-unbm]').forEach(b=>b.onclick=async()=>{
   b.disabled=true;
   try{
    const out=await api('/library/'+encodeURIComponent(b.dataset.unbm)+'/bookmark',{method:'PUT'});
    if(out.saved)savedSet.add(b.dataset.unbm);else savedSet.delete(b.dataset.unbm);
    toast('已取消收藏');await loadSaved();
   }catch(e){b.disabled=false;toast(e.message)}
  });
  bindQuickAdd();
  bindPreview(rows);
  bindTiltCards($('#resource-grid'),'.resource',4.5);
 };

 document.querySelectorAll('[data-lib-tab]').forEach(btn=>btn.onclick=()=>{
  const next=btn.dataset.libTab;if(next===activeTab)return;
  activeTab=next;syncTabUI();
  if(activeTab==='discover')loadDiscover(currentQuery,activeCat);else if(activeTab==='saved')loadSaved();else loadShaders();
 });
 document.querySelectorAll('[data-cat]').forEach(btn=>btn.onclick=()=>{
  if(activeTab!=='discover')return;
  page=0;loadDiscover($('#findmod').value,btn.dataset.cat);
 });
 $('#online-search-form').onsubmit=e=>{e.preventDefault();page=0;loadDiscover($('#findmod').value,activeCat)};
 $('#reset-search').onclick=()=>{$('#findmod').value='';page=0;loadDiscover('',activeCat)};
 $('#mod-prev').onclick=()=>{if(page>0){page--;loadDiscover(currentQuery,activeCat)}}; $('#mod-next').onclick=()=>{if((page+1)*12<total){page++;loadDiscover(currentQuery,activeCat)}};
 $('#conflict-map').onclick=()=>openConflictGraph().catch(e=>toast(e.message));
 syncTabUI();
 if(activeTab==='shaders')await loadShaders();else await loadDiscover('','');
}
async function benchView(){
 const [s,rows]=await Promise.all([api('/pack'),api('/library')]);const dict={...Object.fromEntries(rows.map(x=>[x.slug,x])),...(s.pins||{})};
 const choices = s.recommendations || (s.recommendation ? [s.recommendation] : []);
 const cards = choices.map((item,index)=>{
   const added = s.mods.includes(item.slug);
   return `<li><strong>${esc(item.title)}</strong><p>${esc(item.reason||'')}</p><button class="small" data-op="choose" data-k="${esc(item.slug)}" aria-label="${added?'已加入':'加入'}第 ${index+1} 项 ${esc(item.title)}" ${added?'disabled':''}>${added?'已加入':'加入草稿'}</button></li>`;
 }).join('');
 const latestList = s.messages.map(message=>message[2]).lastIndexOf('recommendations');
 const choiceList = cards ? `<ol aria-label="最近推荐的 Mod">${cards}</ol>` : '';
 const messages = s.messages.map(([question,answer],index)=>{
   const showCards = choiceList && index===latestList;
   return `<p><b>你：</b>${esc(question)}<br>工坊：${showCards?'':esc(answer).replaceAll("\n","<br>")}</p>${showCards?choiceList:''}`;
 }).join('');
 const shaderRows=(s.shaders||[]).map(k=>({key:k,...(s.shader_pins?.[k]||{})}));
 $('#content').innerHTML=head('我的整合包','私人草稿 · Java 1.20.1 / Fabric 0.19.4','<div class="page-head-actions"><button class="small ghost" id="pack-tree-btn">🌿 演化图谱</button><button class="small ghost" id="share-pack">分享给好友</button><button id="pack-export">生成最终包 ↓</button></div>')+`<div id="pack-presets-bar"></div><div id="pack-health-slot"></div><div class="pack-origin"><b>草稿来源 · ${esc(s.origin?.label||"初始轻量生存包")}</b><small>新增：${esc(s.diff?.added.join("、")||"无")}　移除：${esc(s.diff?.removed.join("、")||"无")}</small></div><div class="benches"><section class="panel"><h3>组件清单 · ${s.mods.length+shaderRows.length}</h3><div class="pack-component-group"><h4>🧩 Mod · ${s.mods.length}</h4>${s.mods.map(k=>`<div class="packrow"><img src="${asset(dict[k]?.icon)||'/static/images/fabric-api.jpg'}" alt=""><strong>${esc(dict[k]?.title||k)}<small>${esc(dict[k]?.version||'')}</small></strong><button class="small ghost" data-op="${s.locks.includes(k)?'unlock':'lock'}" data-k="${esc(k)}">${s.locks.includes(k)?'已锁定':'锁定'}</button><button class="small ghost" data-op="remove" data-k="${esc(k)}">移除</button></div>`).join('')||'<p class="hint">当前草稿没有 Mod</p>'}</div><div class="pack-component-group pack-shader-group"><h4>🌈 光影包 · ${shaderRows.length}</h4>${shaderRows.map(x=>`<div class="packrow"><img src="${asset(x.thumbnail_url)||'/static/images/fabric-api.jpg'}" alt=""><strong>${esc(x.title||x.name||x.key)}<small>${esc(x.version||'')}</small></strong><button class="small ghost" data-remove-shader="${esc(x.key)}">移除</button></div>`).join('')||'<p class="hint">当前草稿没有光影包</p>'}</div><button class="small" id="sync-pack-shaders">安装到游戏</button><p class="hint" id="pack-install-status">将草稿中的 Mod 和光影安装到游戏目录；光影需在游戏内选择启用。</p><p>改动：${esc(s.last)}</p><button class="small ghost" data-op="undo" ${s.history.length?'':'disabled'}>撤销上一轮</button> <button id="go-library" class="small ghost">发现更多 Mod</button></section><section class="panel"><h3>AI 对话改包 <small>${s.online?'在线模型':'离线指令 + 联网查库'}</small></h3><div class="ai-chat-feed">${messages}${latestList===-1?choiceList:''}</div><form id="adjust"><label>想找什么，或怎么改包？</label><input name="q" required maxlength="400" placeholder="${s.online?'例如：找一个只显示小地图的 Mod':'例如：加上配方查询'}"><button type="submit">发送</button></form><p class="hint">${s.online?'问「推荐一个小地图」会先显示理由，由你点加入。说「帮我选一个小地图并加入」会直接修改草稿。':'离线模式支持添加、移除、锁定与撤销。'}<br><a href="#ai" class="ai-inline">查看 AI 模型与配置入口 →</a></p></section></div>`;
 document.querySelectorAll('[data-remove-shader]').forEach(b=>b.onclick=async()=>{try{await api('/pack/shaders',{method:'POST',body:{slugs:(s.shaders||[]).filter(k=>k!==b.dataset.removeShader)}});await benchView()}catch(e){toast(e.message)}});
 const syncShaders=$('#sync-pack-shaders');if(syncShaders)syncShaders.onclick=async()=>{
  const status=$('#pack-install-status');syncShaders.disabled=true;
  const poll=async(path)=>{for(;;){const x=await api(path);if(x.task.status==='failed')throw Error(x.task.error||'安装失败');if(x.task.status==='success')return x;status.textContent=x.task.detail||'正在安装…';await new Promise(r=>setTimeout(r,800));}};
  try{
   if((s.shaders||[]).length){status.textContent='正在检查光影前置兼容性…';await api('/pack/shaders',{method:'POST',body:{slugs:s.shaders}});}
   status.textContent='正在安装 Mod…';await api('/launch/mods/sync',{method:'POST',body:{remove_extra:false}});const mods=await poll('/launch/mods/plan');
   if((s.shaders||[]).length){status.textContent='正在安装光影…';await api('/launch/shaders/sync',{method:'POST'});await poll('/launch/shaders/plan');}
   status.textContent=mods.plan.extra_count?`安装完成。游戏目录还有 ${mods.plan.extra_count} 个草稿外的 Mod，请在启动页查看，避免版本冲突。`:'安装完成；光影请在游戏内选择启用。';toast('整合包已安装到游戏');
  }catch(e){status.textContent='安装失败：'+e.message;toast(e.message)}finally{syncShaders.disabled=false}
 };
 $('#go-library').onclick=()=>navigate('library');$('#pack-tree-btn').onclick=()=>openCommunityTreeModal({api,toast,navigate});renderPresetBar($('#pack-presets-bar'),{api,openModal,toast,esc,onReload:benchView});renderHealthDashboard($('#pack-health-slot'),{api,toast,esc,onReload:benchView,onOpenConflicts:()=>openConflictGraph().catch(e=>toast(e.message)),onGotoLaunch:()=>navigate('launch')});let pendingRequest;
 async function act(op,value=''){
   if(!pendingRequest || pendingRequest.op!==op || pendingRequest.value!==value){
     pendingRequest={op,value,request_id:Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')};
   }
   try{await api('/pack/action',{method:'POST',body:pendingRequest});await benchView()}catch(e){toast(e.message)}
 }
 document.querySelectorAll('[data-op]').forEach(b=>b.onclick=()=>act(b.dataset.op,b.dataset.k));
 $('#adjust').onsubmit=async e=>{
   e.preventDefault();
   const form=e.currentTarget, send=form.querySelector('button');
   if(send.disabled)return;
   send.disabled=true;
   send.textContent='处理中…';
   try{await act('chat',form.elements.q.value)}finally{send.disabled=false;send.textContent='发送'}
 };
 $('#share-pack').onclick=()=>openSharePackTo().catch(e=>toast(e.message));$('#pack-export').onclick=async()=>{try{const x=await api('/pack/export',{method:'POST'});openModal('已生成整合包',`<p>取包码（24 小时有效）</p><h2>${esc(x.code)}</h2><p>电脑上打开 <a href="/pickup">取包页</a>，或直接下载。</p><a class="download" download href="${esc(x.url)}">下载最终 .mrpack ↓</a><p class="hint">启动器首次安装需要联网获取对应版本。取包码仅分享给需要的人。</p>`)}catch(e){toast(e.message)}}}


async function loadProfiles() {
  try {
    const map = await api("/profiles/map");
    setProfileMap(map);
    const me = map[String(state.user?.id)];
    if (me && state.user) state.user = { ...state.user, ...me };
  } catch {}
}

try {
  state.user = await api("/auth/me");
  if ((state.user.role==="admin")!==adminPage) throw Error("角色入口不匹配");
  await loadProfiles();
  state.view = state.user.role === "admin" ? "dashboard" : landing();
  shell();
  await renderView();
} catch {
  loginView();
}

export { api, esc, openModal, toast, state, navigate };
