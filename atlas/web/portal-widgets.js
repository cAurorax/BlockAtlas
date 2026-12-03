/**
 * Portal Left & Right Editorial Side Widgets for 玩家广场
 * Pure local rendering + lightweight non-blocking hydration from existing APIs.
 */

import { avatarUrl, userProfileMeta } from './avatars.js';

const SPLASH_QUOTES = [
  ['一格草方块，亦能撑起整座天空之城。', '方块工坊'],
  ['好用的整合包，讲究性能与玩法的平衡。', 'Redstone Note'],
  ['遇到神秘光影与界面？截张图就能溯源。', 'AI 视觉工坊'],
  ['先体检，再导出；每一次派生都留有演化谱系。', 'Pack Tree'],
  ['与朋友一起建家，永远是 Minecraft 最好的模组。', 'Overworld'],
  ['别堆叠无意义的日志，把配置交给直观的数据。', 'Launch Cockpit'],
];

const BIOME_DAYS = [
  { mode: 'day', badge: '主世界 · 晴空微风', sky: '晴昼 22°C', sub: '光照 15 · 适宜建筑探索', icon: 'sun' },
  { mode: 'night', badge: '观测台 · 繁星夜空', sky: '星夜 16°C', sub: '幻翼出没 · 记得点亮红石灯', icon: 'moon' },
];

function sunMoonSvg(kind) {
  if (kind === 'moon') {
    return `<svg width="34" height="34" viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true">
      <path fill="#fde68a" d="M6 2h5v2H8v1H6v6h2v1h3v2H6v-1H4v-2H3V5h1V3h2z"/>
      <path fill="#a78bfa" d="M12 3h1v1h-1zM13 6h1v1h-1zM11 8h2v1h-2z"/>
    </svg>`;
  }
  return `<svg width="34" height="34" viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true">
    <rect x="5" y="5" width="6" height="6" fill="#facc15"/>
    <rect x="6" y="6" width="4" height="4" fill="#fef08a"/>
    <path fill="#fbbf24" d="M7 2h2v2H7zM7 12h2v2H7zM2 7h2v2H2zM12 7h2v2h-2zM4 4h1v1H4zM11 4h1v1h-1zM4 11h1v1H4zM11 11h1v1h-1z"/>
  </svg>`;
}

export function renderPortalLeft(host, { user, posts = [], api, esc, navigate, onTagPick, onCreatePost }) {
  if (!host) return;
  const tagCounts = new Map();
  for (const p of posts) {
    for (const t of p.tags || []) {
      tagCounts.set(t, (tagCounts.get(t) || 0) + 1);
    }
  }
  for (const fallback of ['生存', '合成', '优化', '建筑']) {
    if (tagCounts.size >= 6) break;
    if (!tagCounts.has(fallback)) tagCounts.set(fallback, 0);
  }
  const tagsHtml = [...tagCounts.entries()]
    .slice(0, 8)
    .map(([t]) => `<button type="button" class="portal-tag-chip" data-portal-tag="${esc(t)}"># ${esc(t)}</button>`)
    .join('');

  const prof = userProfileMeta(user.id);
  const avSrc = avatarUrl(user.id);
  const playstyle = prof?.playstyle || '生存探索';
  const bio = prof?.bio || '';

  host.innerHTML = `
    <section class="panel portal-profile">
      <div class="portal-avatar-frame">
        <img src="${esc(avSrc)}" alt="${esc(user.nickname)}" width="74" height="74">
        <span class="portal-online-dot" title="在线玩家"></span>
      </div>
      <div class="portal-user-name">
        <strong>${esc(user.nickname)}</strong>
        <span class="portal-verified" title="认证玩家">✓</span>
      </div>
      <small class="portal-user-handle">@${esc(user.username)} · ${esc(playstyle)}</small>
      ${bio ? `<p class="portal-user-bio">${esc(bio)}</p>` : ''}
      <div class="portal-user-stats">
        <button type="button" data-go-stat="mine"><b id="ps-posts">-</b><span>动态</span></button>
        <button type="button" data-go-stat="bench"><b id="ps-mods">-</b><span>组件</span></button>
        <button type="button" data-go-stat="friends"><b id="ps-friends">-</b><span>好友</span></button>
      </div>
      <div class="portal-profile-actions">
        <button type="button" class="small" id="ps-new-post">＋ 发帖</button>
        <button type="button" class="small ghost" data-go-stat="bench">工作台</button>
      </div>
    </section>

    <section class="panel portal-pack-mini" id="portal-pack-mini">
      <div class="portal-card-cap"><span>当前草稿体检</span><small id="ps-grade-pill">检测中</small></div>
      <div class="portal-pack-row">
        <div class="portal-pack-score"><b id="ps-health-score">--</b><span>HEALTH</span></div>
        <div class="portal-pack-meta">
          <strong id="ps-pack-origin">私人整合包草稿</strong>
          <small id="ps-pack-summary">正在读取组件状态…</small>
        </div>
      </div>
      <button type="button" class="small ghost portal-wide-btn" data-go-stat="bench">打开工作台 →</button>
    </section>

    <section class="panel portal-tags-card">
      <div class="portal-card-cap"><span>热门标签</span><small>点击筛选</small></div>
      <div class="portal-tag-cloud">${tagsHtml}</div>
    </section>`;

  host.querySelector('#ps-new-post')?.addEventListener('click', () => onCreatePost?.());
  host.querySelectorAll('[data-go-stat]').forEach((btn) => {
    btn.onclick = () => navigate?.(btn.dataset.goStat);
  });
  host.querySelectorAll('[data-portal-tag]').forEach((btn) => {
    btn.onclick = () => onTagPick?.(btn.dataset.portalTag);
  });

  Promise.all([
    api('/posts?scope=mine&page=1').catch(() => null),
    api('/pack').catch(() => null),
    api('/pack/health').catch(() => null),
    api('/friends').catch(() => null),
  ]).then(([mine, pack, health, friends]) => {
    if (!host.isConnected) return;
    const postCount = host.querySelector('#ps-posts');
    const modCount = host.querySelector('#ps-mods');
    const friendCount = host.querySelector('#ps-friends');
    if (postCount && mine) postCount.textContent = String(mine.total ?? mine.items?.length ?? 0);
    if (modCount && pack) modCount.textContent = String(pack.mods?.length ?? 0);
    if (friendCount && Array.isArray(friends)) {
      friendCount.textContent = String(friends.filter((f) => f.status === 'accepted').length);
    }
    const scoreEl = host.querySelector('#ps-health-score');
    const gradeEl = host.querySelector('#ps-grade-pill');
    const originEl = host.querySelector('#ps-pack-origin');
    const summaryEl = host.querySelector('#ps-pack-summary');
    if (health && scoreEl && gradeEl) {
      scoreEl.textContent = String(health.score ?? 88);
      gradeEl.textContent = `${health.grade || 'A'} 级`;
      gradeEl.className = `grade-tag grade-${String(health.grade || 'a').toLowerCase()}`;
      if (summaryEl) summaryEl.textContent = `${health.mod_count ?? 0} 个 Mod · ${(health.issues || []).length ? `${health.issues.length} 项可优化` : '五维全部健康'}`;
    }
    if (pack?.origin?.label && originEl) {
      originEl.textContent = pack.origin.label;
    }
  });
}

export function renderPortalRight(host, { totalPosts = 0, navigate, openTree }) {
  if (!host) return;
  const hour = new Date().getHours();
  let skyIdx = hour >= 6 && hour < 19 ? 0 : 1;
  let quoteIdx = Math.floor(Math.random() * SPLASH_QUOTES.length);

  const clockStr = () =>
    new Date().toLocaleTimeString('zh-CN', {
      timeZone: 'Asia/Shanghai',
      hour: '2-digit',
      minute: '2-digit',
    });

  const paintWeather = () => {
    const w = BIOME_DAYS[skyIdx];
    const box = host.querySelector('#pw-sky-box');
    if (!box) return;
    box.dataset.sky = w.mode;
    box.innerHTML = `
      <div class="portal-card-cap"><span>主世界天象</span><button type="button" class="mini-pill-btn" id="pw-toggle-sky">${w.mode === 'day' ? '🌙 切夜' : '☀ 切昼'}</button></div>
      <div class="pw-main">
        <div class="pw-icon">${sunMoonSvg(w.icon)}</div>
        <div>
          <strong>${w.sky}</strong>
          <small>${clockStr()} · ${w.badge}</small>
        </div>
      </div>
      <div class="pw-foot"><span>${w.sub}</span><span class="pw-live-dot">1.20.1</span></div>`;
    box.querySelector('#pw-toggle-sky').onclick = () => {
      skyIdx = 1 - skyIdx;
      paintWeather();
    };
  };

  const paintQuote = () => {
    const [line, author] = SPLASH_QUOTES[quoteIdx % SPLASH_QUOTES.length];
    const qBox = host.querySelector('#pw-quote-box');
    if (!qBox) return;
    qBox.innerHTML = `
      <div class="portal-card-cap"><span>工坊一言</span><button type="button" class="mini-pill-btn" id="pw-next-quote" title="换一条">↻</button></div>
      <blockquote>${line}</blockquote>
      <small>—— ${author}</small>`;
    qBox.querySelector('#pw-next-quote').onclick = () => {
      quoteIdx = (quoteIdx + 1) % SPLASH_QUOTES.length;
      paintQuote();
    };
  };

  host.innerHTML = `
    <section class="panel portal-weather" id="pw-sky-box"></section>
    <section class="panel portal-quote" id="pw-quote-box"></section>
    <section class="panel portal-stats">
      <div class="portal-card-cap"><span>工坊直达</span><small>CRAFTING</small></div>
      <div class="ps-kpi-grid">
        <div><b>${Number(totalPosts)}</b><span>广场动态</span></div>
        <div><b>1.20.1</b><span>Fabric 生态</span></div>
      </div>
      <div class="ps-quick-links">
        <button type="button" class="small ghost" data-rgo="vision">🔍 截图找 Mod</button>
        <button type="button" class="small ghost" data-rgo="library">🌐 发现 Mod</button>
        <button type="button" class="small ghost" id="pw-open-tree">🌿 演化图谱</button>
        <button type="button" class="small ghost" data-rgo="launch">▶ 启动控制</button>
      </div>
    </section>`;

  paintWeather();
  paintQuote();
  host.querySelectorAll('[data-rgo]').forEach((b) => {
    b.onclick = () => navigate?.(b.dataset.rgo);
  });
  host.querySelector('#pw-open-tree')?.addEventListener('click', () => openTree?.());
}
