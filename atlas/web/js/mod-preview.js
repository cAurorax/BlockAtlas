import { createCubeEl } from './voxel-3d.js';

const UNIT = 26;

const cube = (gx, gy, gz, block, extra = {}) => ({
  block,
  size: extra.size || UNIT,
  x: gx * UNIT,
  y: gy * UNIT,
  z: gz * UNIT,
  staticPos: !extra.floatDelay,
  ...extra,
});

function demoCube(block, label, extra = {}) {
  return cube(1, 0, 1, block, {
    size: UNIT * 1.08,
    label,
    action: 'demo',
    interactive: true,
    glow: true,
    ...extra,
  });
}

function plate(blocks, top = 'grass') {
  for (let gx = -1; gx <= 1; gx++) {
    for (let gz = -1; gz <= 1; gz++) blocks.push(cube(gx, 1, gz, top));
  }
  return blocks;
}

const SCENES = {
  tree: {
    key: 'tree',
    name: '连锁伐木',
    intro: 'FallingTree 官方实机演示：砍一块木头，整棵树按所选模式一起处理。',
    media: [
      {
        type: 'gif',
        src: '/static/images/mod-preview/fallingtree-demo.gif',
        label: '官方 GIF：Instantaneous / Shift down',
        note: '官方提供 4 种模式：Instantaneous、Shift down、Fall items、Fall blocks。',
      },
    ],
  },

  recipe: {
    key: 'recipe',
    name: '配方查询',
    intro: 'JEI 官方实机图：物品清单、配方 GUI、Uses/Recipes 查询。',
    media: [
      {
        type: 'ui',
        src: '/static/images/mod-preview/jei-recipe-gui.png',
        label: '官方实机：JEI 配方 GUI',
        note: '悬停物品按 R 看配方、按 U 看用途；官方定位是稳定且高性能的物品与配方查看器。',
      },
      {
        type: 'ui',
        src: '/static/images/mod-preview/jei-header.jpeg',
        label: '官方展示：高分辨率界面',
        note: '物品清单支持搜索、按 Mod 过滤（@mod）与多关键词组合。',
      },
    ],
  },

  hunger: {
    key: 'hunger',
    name: '饥饿 HUD',
    intro: 'AppleSkin 官方 HUD：在原版饥饿条上叠加饱和度、消耗与可恢复量提示。',
    media: [
      {
        type: 'hud',
        src: '/static/images/mod-preview/appleskin-hunger.png',
        label: '官方 HUD：饥饿条 + 饱和度覆盖层',
        note: '绿色/黄色覆盖层显示饱和度，不改动原版饥饿机制。',
      },
      {
        type: 'hud',
        src: '/static/images/mod-preview/appleskin-saturation.png',
        label: '饱和度与消耗可视化',
        note: '官方说明：显示 saturation / exhaustion，并同步到客户端。',
      },
      {
        type: 'hud',
        src: '/static/images/mod-preview/appleskin-health.png',
        label: '手持食物时显示可恢复生命',
        note: '手持食物会在生命条上叠加可恢复量。',
      },
    ],
  },

  performance: {
    key: 'performance',
    name: '性能优化',
    intro: 'Sodium 官方对比图：渲染优化与画面改进，不是凭空编的 FPS 数字。',
    media: [
      {
        type: 'compare',
        src: '/static/images/mod-preview/sodium-comparison.png',
        label: '官方对比：Sodium 0.5.2',
        note: '官方说明：优化渲染器，帧率可提升 300% 或更多。',
      },
      {
        type: 'compare',
        src: '/static/images/mod-preview/sodium-underwater.webp',
        label: '水下光照改进',
        note: '官方图：修复平滑光照在水下的问题。',
      },
      {
        type: 'compare',
        src: '/static/images/mod-preview/sodium-biome.webp',
        label: '群系过渡改进',
        note: '官方图：跨方块的渐变让群系过渡更自然。',
      },
      {
        type: 'compare',
        src: '/static/images/mod-preview/sodium-fluid.webp',
        label: '流体渲染改进',
        note: '官方图：为所有流体加入平滑光照。',
      },
      {
        type: 'compare',
        src: '/static/images/mod-preview/sodium-shading.webp',
        label: '方块阴影改进',
        note: '官方图：方块阴影更平滑、一致。',
      },
    ],
  },

  shader: {
    key: 'shader',
    name: '光影效果',
    intro: 'Iris 官方图库：展示光影包加载后的真实天空、阴影与地貌。',
    media: [
      {
        type: 'shader',
        src: '/static/images/mod-preview/iris-sunset.png',
        label: 'A nice sunset · Complementary Shaders',
        note: '官方图库：Iris 加载 Complementary 光影后的日落。',
      },
      {
        type: 'shader',
        src: '/static/images/mod-preview/iris-mountain.png',
        label: 'Wide Mountain · Complementary Shaders',
        note: '官方图库：山脉与天空的光影效果。',
      },
      {
        type: 'shader',
        src: '/static/images/mod-preview/iris-crying-obsidian.png',
        label: 'Crying Obsidian Sky',
        note: '官方图库：不同光影包下的天空表现。',
      },
      {
        type: 'shader',
        src: '/static/images/mod-preview/iris-grand-teton.png',
        label: 'Grand Teton National Park · Continuum',
        note: '官方精选图：Iris 兼容现有 OptiFine 光影包。',
      },
    ],
  },

  map: {
    key: 'map',
    name: '地图导航',
    intro: 'Xaero’s Minimap 官方图：旋转方形/圆形小地图、实体图标、路标与坐标。',
    media: [
      {
        type: 'map',
        src: '/static/images/mod-preview/xaeros-minimap.png',
        label: '官方图：方形与圆形小地图',
        note: '实体以头颅/彩色点显示；路标、坐标、方向都在原版风格 HUD 上。',
      },
    ],
  },

  foundation: {
    key: 'foundation',
    name: '基础依赖',
    intro: 'Fabric API 官方资料：这是 Fabric 模组生态的基础钩子与互操作层。',
    media: [
      {
        type: 'icon',
        src: '/static/images/mod-preview/fabric-api-icon.png',
        label: 'Fabric API 官方图标',
        note: '官方说明：提供粒子、群系、维度、注册表同步、崩溃报告等基础能力。',
      },
    ],
  },

  core: {
    key: 'core',
    name: '通用能力',
    intro: '未收录专属实机素材的 Mod：显示官方图标与项目真实数据，不再绘制假 3D 效果。',
  },
};

function classify(item) {
  const text = [item.slug, item.title, item.description, ...(item.categories || [])]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  if (/fallingtree|chop|tree|伐木|连锁/.test(text)) return 'tree';
  if (/\bjei\b|recipe|配方|物品查询/.test(text)) return 'recipe';
  if (/appleskin|hunger|饥饿|食物|饱和度/.test(text)) return 'hunger';
  if (/iris|shader|光影|光核|optifine/.test(text)) return 'shader';
  if (/sodium|fps|performance|optim|性能|优化|渲染/.test(text)) return 'performance';
  if (/journeymap|xaeros|map|小地图|地图/.test(text)) return 'map';
  if (/fabric-api|fabric api|基础依赖|library/.test(text)) return 'foundation';
  return 'core';
}

function safeIcon(icon, esc) {
  const value = icon || '';
  return /^(\/static\/|https:\/\/cdn\.modrinth\.com\/)/.test(value) ? esc(value) : '';
}

function cachedItem(slug) {
  try {
    return JSON.parse(sessionStorage.getItem('atlas-mod-preview:' + slug) || 'null');
  } catch {
    return null;
  }
}

function mountStage(stage, island, onActivate) {
  let rotX = -21;
  let rotY = -36;
  let targetX = rotX;
  let targetY = rotY;
  let dragging = false;
  let startX = 0;
  let startY = 0;
  let dragMoved = 0;
  let last = performance.now();
  let raf = 0;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const apply = () => {
    island.style.transform = `rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg)`;
  };
  apply();

  const down = (event) => {
    if (event.button && event.button !== 0) return;
    dragging = true;
    dragMoved = 0;
    startX = event.clientX;
    startY = event.clientY;
    stage.classList.add('is-dragging');
  };
  const move = (event) => {
    if (!dragging) return;
    const dx = event.clientX - startX;
    const dy = event.clientY - startY;
    startX = event.clientX;
    startY = event.clientY;
    dragMoved += Math.abs(dx) + Math.abs(dy);
    targetY += dx * 0.55;
    targetX = Math.max(-52, Math.min(18, targetX - dy * 0.42));
  };
  const up = () => {
    if (!dragging) return;
    dragging = false;
    stage.classList.remove('is-dragging');
  };
  const click = (event) => {
    if (dragMoved > 8) return;
    if (!event.target.closest('[data-vx-action="demo"]')) return;
    onActivate();
  };
  const tick = (now) => {
    if (!stage.isConnected) {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
      return;
    }
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    if (!dragging && !reduce && !document.hidden) targetY += dt * 10;
    rotX += (targetX - rotX) * 0.14;
    rotY += (targetY - rotY) * 0.14;
    apply();
    raf = requestAnimationFrame(tick);
  };

  stage.addEventListener('pointerdown', down);
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
  window.addEventListener('pointercancel', up);
  stage.addEventListener('click', click);
  if (!reduce) raf = requestAnimationFrame(tick);

  return () => {
    cancelAnimationFrame(raf);
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', up);
    window.removeEventListener('pointercancel', up);
  };
}

export async function modPreviewView(slug, { api, esc, toast, navigate, onConflicts }) {
  const target = document.querySelector('#content');
  if (!target) return;
  const key = decodeURIComponent(slug || '');
  const [library, pack, graph, cached] = await Promise.all([
    api('/library').catch(() => []),
    api('/pack').catch(() => ({ mods: [] })),
    api('/conflicts').catch(() => ({ nodes: [] })),
    Promise.resolve(cachedItem(key)),
  ]);
  let item = cached || library.find((row) => row.slug === key);
  if (!item) {
    const search = await api('/library/search?' + new URLSearchParams({ q: key, limit: 12 })).catch(() => null);
    item = search?.items?.find((row) => row.slug === key);
  }
  item = item || { slug: key, title: key, description: '', version: '', source: '', icon: '' };

  const notes = library.some((row) => row.slug === key)
    ? await api('/library/' + encodeURIComponent(key) + '/notes').catch(() => null)
    : null;
  const node = (graph.nodes || []).find((row) => row.slug === key) || {};
  const scene = SCENES[classify(item)] || SCENES.core;
  const title = item.title || key;
  const icon = safeIcon(item.icon, esc);
  const mediaItems = scene.media || (scene.key === 'core'
    ? [{ type: 'icon', src: icon || '/static/images/fabric-api.jpg', label: '官方项目图标', note: '该 Mod 暂未收录专属实机素材；这里展示官方图标与项目真实数据。' }]
    : null);
  const isMedia = !!mediaItems;
  const source = /^https?:\/\//.test(item.source || '') ? esc(item.source) : '';
  const inDraft = (pack.mods || []).includes(key);
  const required = item.required || node.required || [];
  const conflicts = item.conflicts || node.conflicts || [];
  const titleOf = (value) =>
    library.find((row) => row.slug === value)?.title || node.title || value;
  const noteRows = (notes?.notes || []).slice(0, 3);

  target.innerHTML = `<section class="mp-page">
    <div class="mp-nav">
      <button type="button" class="small ghost" id="mp-back">← 返回资源库</button>
      <span class="mp-crumb">资源库 / 功能预览 / <b>${esc(title)}</b></span>
    </div>
    <div class="mp-grid">
      <section class="mp-stage-card">
        <div class="mp-stage mp-scene-${scene.key}${isMedia ? ' mp-media-mode' : ''}" id="mp-stage" aria-label="${esc(title)} 的功能预览">
          ${isMedia ? '<div class="mp-media" id="mp-media"></div>' : '<div class="mp-scene"><div class="mp-island" id="mp-island"></div></div>'}
          ${isMedia ? '' : '<div class="mp-beam" aria-hidden="true"></div>'}
          <div class="mp-overlay" id="mp-overlay"></div>
          <div class="mp-hint">${isMedia ? '官方实机素材 · 点演示切换' : '拖拽旋转 360° · 点击发光方块演示功能'}</div>
        </div>
        <div class="mp-controls">
          <button type="button" class="mp-demo-btn" id="mp-demo">${isMedia ? '▶ 切换实机素材' : '▶ 演示功能'}</button>
          <span id="mp-status">${esc(scene.intro)}</span>
        </div>
      </section>
      <aside class="mp-info">
        <div class="mp-hero">
          ${icon ? `<img src="${icon}" alt="">` : `<span class="mp-letter">${esc(title.slice(0, 1))}</span>`}
          <div><span class="mc-pill">${esc(scene.name)}</span><h1>${esc(title)}</h1><p>${esc(item.version || '1.20.1 / Fabric')}</p></div>
        </div>
        <p class="mp-desc">${esc(item.description || '这个 Mod 的功能预览。点击左侧发光方块查看它在游戏里解决的问题。')}</p>
        <div class="mp-meta">
          <span>草稿状态</span><b class="${inDraft ? 'ok' : ''}">${inDraft ? '已在草稿中' : '尚未加入'}</b>
        </div>
        <div class="mp-section"><h2>必需依赖</h2><div class="mp-chips">${required.length ? required.map((s) => `<span>${esc(titleOf(s))}</span>`).join('') : '<span>无必需依赖</span>'}</div></div>
        <div class="mp-section"><h2>声明冲突</h2><div class="mp-chips">${conflicts.length ? conflicts.map((s) => `<span class="bad">${esc(titleOf(s))}</span>`).join('') : '<span class="ok">未发现声明冲突</span>'}</div></div>
        <div class="mp-section"><h2>玩家实测</h2>${noteRows.length ? noteRows.map((n) => `<p class="mp-note"><b>${esc(n.nickname || '玩家')} · ${esc(n.result || '')}</b><small>${esc(n.version || '')}</small><br>${esc(n.note || '')}</p>`).join('') : '<p class="mp-empty">还没有玩家提交实测记录。</p>'}</div>
        <div class="mp-actions">
          <button type="button" id="mp-add" ${inDraft ? 'disabled' : ''}>${inDraft ? '已在草稿 ✓' : '＋ 加入草稿'}</button>
          <button type="button" class="ghost" id="mp-conflicts">查看冲突图</button>
          ${source ? `<a class="ghost" href="${source}" target="_blank" rel="noopener">原始页面 ↗</a>` : ''}
        </div>
      </aside>
    </div>
  </section>`;

  const stage = target.querySelector('#mp-stage');
  const island = target.querySelector('#mp-island');
  const media = target.querySelector('#mp-media');
  const overlay = target.querySelector('#mp-overlay');
  const status = target.querySelector('#mp-status');
  const buttons = target.querySelectorAll('.mp-demo-btn, [data-vx-action="demo"]');

  if (!isMedia) {
    for (const config of scene.build()) {
      const el = createCubeEl(config);
      if (config.cls) el.classList.add(config.cls);
      island.appendChild(el);
    }
  }

  const stageClasses = ['mp-tree-chop', 'mp-tree-collect', 'mp-recipe-on', 'mp-hunger-on', 'mp-perf-on', 'mp-shader-on', 'mp-map-on', 'mp-foundation-on', 'mp-core-on'];
  let step = -1;
  const showStep = () => {
    if (isMedia) {
      step = (step + 1) % mediaItems.length;
      const shot = mediaItems[step];
      media.innerHTML = `<figure class="mp-shot ${shot.type || ''}"><img src="${esc(shot.src)}" alt="${esc(shot.label)}"><figcaption>${esc(shot.label)}</figcaption></figure>`;
      overlay.innerHTML = `<span class="mp-chip">官方说明</span><span class="mp-sub">${esc(shot.note || '')}</span>`;
      status.textContent = shot.label;
      return;
    }
    step = (step + 1) % scene.steps.length;
    const current = scene.steps[step];
    stage.classList.remove(...stageClasses);
    if (current.stageClass) stage.classList.add(current.stageClass);
    overlay.innerHTML = current.overlay;
    status.textContent = current.label;
    island.querySelectorAll('.vx-bounce').forEach((el) => el.classList.remove('vx-bounce'));
  };
  buttons.forEach((button) => {
    button.onclick = showStep;
  });
  if (isMedia) showStep();
  else mountStage(stage, island, showStep);

  target.querySelector('#mp-back').onclick = () => navigate('library');
  target.querySelector('#mp-conflicts').onclick = () => onConflicts?.();
  target.querySelector('#mp-add').onclick = async (event) => {
    const button = event.currentTarget;
    const original = button.textContent;
    button.disabled = true;
    button.textContent = '解析依赖中…';
    try {
      const result = await api('/library/quick-add', { method: 'POST', body: { slug: key } });
      button.textContent = '已在草稿 ✓';
      toast(result.auto_deps?.length ? `已加入 ${result.added}（补齐依赖：${result.auto_deps.join('、')}）` : result.last || '已加入草稿');
    } catch (error) {
      button.disabled = false;
      button.textContent = original;
      toast(error.message);
    }
  };
}
