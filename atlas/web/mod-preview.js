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
    intro: 'FallingTree：点发光的斧头标记，看整棵树连锁倒下。',
    build() {
      const blocks = plate([], 'grass');
      blocks.push(
        cube(0, 0, 0, 'oak_log', { cls: 'mp-tree-part' }),
        cube(0, -1, 0, 'oak_log', { cls: 'mp-tree-part' }),
        cube(0, -2, 0, 'oak_log', { cls: 'mp-tree-part' }),
        cube(-1, -3, 0, 'leaves', { cls: 'mp-tree-part' }),
        cube(0, -3, -1, 'leaves', { cls: 'mp-tree-part' }),
        cube(1, -3, 0, 'leaves', { cls: 'mp-tree-part' }),
        cube(0, -4, 0, 'leaves', { cls: 'mp-tree-part' }),
        demoCube('crafting', '点击演示连锁伐木', { label: '点击演示连锁伐木' }),
      );
      return blocks;
    },
    steps: [
      {
        label: 'FallingTree：整棵树一起倒下',
        stageClass: 'mp-tree-chop',
        overlay: '<span class="mp-chip good">连锁伐木 ✓</span><span class="mp-sub">树干和树叶同时掉落</span>',
      },
      {
        label: '掉落物自动收集，不用逐块砍',
        stageClass: 'mp-tree-collect',
        overlay: '<span class="mp-chip">自动收集 ✓</span><span class="mp-sub">木头直接进入背包</span>',
      },
    ],
  },

  recipe: {
    key: 'recipe',
    name: '配方查询',
    intro: 'JEI：点发光的书本，展开材料到成品的配方网格。',
    build() {
      const blocks = plate([], 'stone');
      blocks.push(
        cube(-1, 0, -1, 'bookshelf'),
        cube(0, 0, -1, 'bookshelf'),
        cube(1, 0, -1, 'bookshelf'),
        cube(-1, 0, 0, 'diamond', { floatDelay: 0 }),
        cube(0, 0, 0, 'emerald', { floatDelay: 0.7 }),
        demoCube('crafting', '点击展开配方', { label: '点击展开配方', x: 1 * UNIT, y: 0, z: 0 }),
      );
      return blocks;
    },
    steps: [
      {
        label: 'JEI：材料 → 成品，一眼看清',
        stageClass: 'mp-recipe-on',
        overlay: `<div class="mp-recipe"><span>钻石</span><b>→</b><span>成品</span></div><span class="mp-sub">按物品查询合成与使用方式</span>`,
      },
      {
        label: '还能反查：这个材料能做什么',
        stageClass: 'mp-recipe-on',
        overlay: '<div class="mp-recipe"><span>材料</span><b>⇄</b><span>用途</span></div><span class="mp-sub">正反双向查询</span>',
      },
    ],
  },

  hunger: {
    key: 'hunger',
    name: '饥饿 HUD',
    intro: 'AppleSkin：点食物方块，查看饥饿值与饱和度提示。',
    build() {
      const blocks = plate([], 'grass');
      blocks.push(
        cube(-1, 0, -1, 'emerald', { size: UNIT * 0.72, floatDelay: 0.2 }),
        cube(0, 0, -1, 'diamond', { size: UNIT * 0.72, floatDelay: 0.8 }),
        cube(1, 0, -1, 'leaves', { size: UNIT * 0.72, floatDelay: 1.4 }),
        demoCube('lamp', '点击显示饥饿条', { label: '点击显示饥饿条' }),
      );
      return blocks;
    },
    steps: [
      {
        label: 'AppleSkin：食物回多少饥饿值，直接显示',
        stageClass: 'mp-hunger-on',
        overlay: '<div class="mp-hunger"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div><span class="mp-sub">饥饿值 +6　饱和度 +7.2</span>',
      },
      {
        label: '过量进食也会给出提示',
        stageClass: 'mp-hunger-on',
        overlay: '<span class="mp-chip warn">已经吃饱了</span><span class="mp-sub">避免浪费食物</span>',
      },
    ],
  },

  performance: {
    key: 'performance',
    name: '性能优化',
    intro: 'Sodium：点性能核心，看帧率与渲染管线变化。',
    build() {
      const blocks = plate([], 'stone');
      blocks.push(
        cube(0, 0, 0, 'beacon', { size: UNIT * 1.12, glow: true }),
        cube(-1.4, -1.1, 0.6, 'diamond', { size: UNIT * 0.6, floatDelay: 0.2 }),
        cube(1.3, -1, -0.6, 'emerald', { size: UNIT * 0.58, floatDelay: 1 }),
        demoCube('beacon', '点击演示帧率提升', { label: '点击演示帧率提升' }),
      );
      return blocks;
    },
    steps: [
      {
        label: 'Sodium：渲染批次减少，帧率上升',
        stageClass: 'mp-perf-on',
        overlay: '<div class="mp-fps"><b>60</b><span>→</span><strong>144 FPS</strong></div><span class="mp-sub">更少的微卡顿</span>',
      },
      {
        label: '视距与区块渲染更顺滑',
        stageClass: 'mp-perf-on',
        overlay: '<div class="mp-speed"><i></i><i></i><i></i></div><span class="mp-sub">渲染管线已优化</span>',
      },
    ],
  },

  shader: {
    key: 'shader',
    name: '光影效果',
    intro: 'Iris / 光影包：点棱镜，看天空与光线变化。',
    build() {
      const blocks = plate([], 'obsidian');
      blocks.push(
        cube(-1, 0, -1, 'amethyst', { glow: true, floatDelay: 0.2 }),
        cube(1, 0, -1, 'diamond', { glow: true, floatDelay: 0.8 }),
        cube(0, -1, 0, 'beacon', { size: UNIT * 1.16, glow: true }),
        demoCube('amethyst', '点击切换光影', { label: '点击切换光影' }),
      );
      return blocks;
    },
    steps: [
      {
        label: '光影开启：天空、阴影和水面一起变化',
        stageClass: 'mp-shader-on',
        overlay: '<span class="mp-chip prism">光影 ON</span><span class="mp-sub">动态光照 / 柔和阴影 / 天空渐变</span>',
      },
      {
        label: '关闭光影，回到基础渲染',
        stageClass: '',
        overlay: '<span class="mp-chip">光影 OFF</span><span class="mp-sub">基础渲染 · 性能优先</span>',
      },
    ],
  },

  map: {
    key: 'map',
    name: '地图导航',
    intro: '小地图 / JourneyMap：展开地图，看玩家位置与标记。',
    build() {
      const blocks = plate([], 'grass');
      blocks.push(
        cube(-1, 0, -1, 'crafting'),
        cube(0, 0, 0, 'diamond', { size: UNIT * 0.72, floatDelay: 0.3 }),
        cube(1, 0, -1, 'emerald', { size: UNIT * 0.72, floatDelay: 0.9 }),
        demoCube('lamp', '点击展开地图', { label: '点击展开地图' }),
      );
      return blocks;
    },
    steps: [
      {
        label: '小地图：玩家位置、地形与标记同步显示',
        stageClass: 'mp-map-on',
        overlay: '<div class="mp-map"><span class="mp-player"></span><span class="mp-marker">家</span></div><span class="mp-sub">再也不怕迷路</span>',
      },
      {
        label: '全屏地图可查看已探索区域',
        stageClass: 'mp-map-on',
        overlay: '<div class="mp-map wide"><span class="mp-marker">矿洞</span><span class="mp-player"></span></div><span class="mp-sub">已探索区域自动记录</span>',
      },
    ],
  },

  foundation: {
    key: 'foundation',
    name: '基础依赖',
    intro: 'Fabric API：地基亮起，依赖链依次连通。',
    build() {
      const blocks = [
        cube(-1, 1, -1, 'obsidian'), cube(0, 1, -1, 'obsidian'), cube(1, 1, -1, 'obsidian'),
        cube(-1, 1, 0, 'obsidian'), cube(0, 1, 0, 'beacon'), cube(1, 1, 0, 'obsidian'),
        cube(-1, 1, 1, 'obsidian'), cube(0, 1, 1, 'obsidian'), cube(1, 1, 1, 'obsidian'),
        demoCube('beacon', '点击查看依赖链', { label: '点击查看依赖链' }),
      ];
      return blocks;
    },
    steps: [
      {
        label: 'Fabric API：基础能力层先就位',
        stageClass: 'mp-foundation-on',
        overlay: '<div class="mp-chain"><span>Fabric Loader</span><b>→</b><span>Fabric API</span><b>→</b><span>其他 Mod</span></div>',
      },
      {
        label: '依赖检查通过，可以安全加载其他 Mod',
        stageClass: 'mp-foundation-on',
        overlay: '<span class="mp-chip good">依赖链完整</span><span class="mp-sub">基础层不会缺席</span>',
      },
    ],
  },

  core: {
    key: 'core',
    name: '通用能力',
    intro: '这个 Mod 的能力核心：点一下查看它在包里的作用。',
    build() {
      const blocks = plate([], 'stone');
      blocks.push(
        cube(0, 0, 0, 'beacon', { size: UNIT * 1.12, glow: true }),
        cube(-1.3, -1, 0.7, 'diamond', { size: UNIT * 0.6, floatDelay: 0.3 }),
        cube(1.3, -1, -0.5, 'amethyst', { size: UNIT * 0.6, floatDelay: 1 }),
        demoCube('crafting', '点击查看能力说明', { label: '点击查看能力说明' }),
      );
      return blocks;
    },
    steps: [
      {
        label: '能力核心：加入草稿后会在启动命令中生效',
        stageClass: 'mp-core-on',
        overlay: '<span class="mp-chip">已识别能力</span><span class="mp-sub">可加入草稿并参与依赖检查</span>',
      },
      {
        label: '同时检查冲突与实测记录',
        stageClass: 'mp-core-on',
        overlay: '<span class="mp-chip good">预检通过</span><span class="mp-sub">没有声明冲突</span>',
      },
    ],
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
  if (/sodium|fps|performance|optim|性能|优化|渲染/.test(text)) return 'performance';
  if (/iris|shader|光影|光核|optifine/.test(text)) return 'shader';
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

  const notes = await api('/library/' + encodeURIComponent(key) + '/notes').catch(() => null);
  const node = (graph.nodes || []).find((row) => row.slug === key) || {};
  const scene = SCENES[classify(item)] || SCENES.core;
  const title = item.title || key;
  const icon = safeIcon(item.icon, esc);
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
      <span class="mp-crumb">资源库 / 3D 功能预览 / <b>${esc(title)}</b></span>
    </div>
    <div class="mp-grid">
      <section class="mp-stage-card">
        <div class="mp-stage mp-scene-${scene.key}" id="mp-stage" aria-label="${esc(title)} 的 3D 功能预览">
          <div class="mp-scene"><div class="mp-island" id="mp-island"></div></div>
          <div class="mp-beam" aria-hidden="true"></div>
          <div class="mp-overlay" id="mp-overlay"></div>
          <div class="mp-hint">拖拽旋转 360° · 点击发光方块演示功能</div>
        </div>
        <div class="mp-controls">
          <button type="button" class="mp-demo-btn" id="mp-demo">▶ 演示功能</button>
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
  const overlay = target.querySelector('#mp-overlay');
  const status = target.querySelector('#mp-status');
  const buttons = target.querySelectorAll('.mp-demo-btn, [data-vx-action="demo"]');

  for (const config of scene.build()) {
    const el = createCubeEl(config);
    if (config.cls) el.classList.add(config.cls);
    island.appendChild(el);
  }

  const stageClasses = ['mp-tree-chop', 'mp-tree-collect', 'mp-recipe-on', 'mp-hunger-on', 'mp-perf-on', 'mp-shader-on', 'mp-map-on', 'mp-foundation-on', 'mp-core-on'];
  let step = -1;
  const showStep = () => {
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
  mountStage(stage, island, showStep);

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
