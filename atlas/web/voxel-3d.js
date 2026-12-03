/**
 * BlockAtlas Offline 3D Voxel, Living Backdrop & Craft Engine
 * Zero external CDN dependencies: procedural 16x16 pixel textures, grid-aligned 3D Minecraft
 * dioramas (14-block Floating Sky-Island & Beacon Pedestal), animated ambient world backdrop,
 * custom XP slider fill helper, 3D specular card tilt, and dual-theme manager.
 */

const THEME_KEY = 'atlas-theme';
const FONT_KEY = 'atlas-font-scale';
const MOTION_KEY = 'atlas-motion';
const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const finePointer = () => window.matchMedia?.('(hover: hover) and (pointer: fine)').matches;

export function getFontScale() {
  const cur = document.documentElement.dataset.font;
  if (cur === 'md' || cur === 'lg' || cur === 'xl') return cur;
  try {
    const saved = localStorage.getItem(FONT_KEY);
    if (saved === 'md' || saved === 'lg' || saved === 'xl') return saved;
  } catch {}
  return 'lg';
}

export function applyFontScale(scale) {
  const next = scale === 'md' || scale === 'xl' ? scale : 'lg';
  document.documentElement.dataset.font = next;
  try {
    localStorage.setItem(FONT_KEY, next);
  } catch {}
  window.dispatchEvent(new CustomEvent('atlas-font-change', { detail: { scale: next } }));
  return next;
}

export function initFontScale() {
  return applyFontScale(getFontScale());
}

export function getBackdropMotion() {
  try {
    return localStorage.getItem(MOTION_KEY) !== 'off';
  } catch {
    return true;
  }
}

export function setBackdropMotion(enabled) {
  const on = Boolean(enabled);
  try {
    localStorage.setItem(MOTION_KEY, on ? 'on' : 'off');
  } catch {}
  const canvas = document.getElementById('vx-world-bg');
  if (canvas) canvas.hidden = !on;
  return on;
}

export function getTheme() {
  const cur = document.documentElement.dataset.theme;
  if (cur === 'light' || cur === 'dark') return cur;
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {}
  return 'dark';
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch {}
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = next === 'dark' ? '#080c0a' : '#21664d';
  syncThemeButtons(next);
  window.dispatchEvent(new CustomEvent('atlas-theme-change', { detail: { theme: next } }));
  return next;
}

export function initTheme() {
  return applyTheme(getTheme());
}

export function toggleTheme() {
  return applyTheme(getTheme() === 'dark' ? 'light' : 'dark');
}

export function syncThemeButtons(theme = getTheme()) {
  document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
    const isDark = theme === 'dark';
    btn.dataset.mode = theme;
    btn.setAttribute('aria-pressed', String(!isDark));
    btn.title = isDark ? '切换为日间工坊配色' : '切换为暗夜黑曜石配色';
    btn.innerHTML = isDark
      ? '<span class="theme-ico" aria-hidden="true">☀</span><span class="theme-txt">日间</span>'
      : '<span class="theme-ico" aria-hidden="true">🌙</span><span class="theme-txt">暗夜</span>';
  });
}

initTheme();
initFontScale();

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

let cachedTextures = null;

function makeTex(seed, painter) {
  const c = document.createElement('canvas');
  c.width = 16;
  c.height = 16;
  const ctx = c.getContext('2d');
  const rng = mulberry32(seed);
  const px = (x, y, color, w = 1, h = 1) => {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
  };
  painter({ ctx, px, rng });
  return c.toDataURL('image/png');
}

function fillNoise(px, rng, colors, x0 = 0, y0 = 0, w = 16, h = 16) {
  for (let y = y0; y < y0 + h; y++) {
    for (let x = x0; x < x0 + w; x++) {
      px(x, y, colors[Math.floor(rng() * colors.length)]);
    }
  }
}

export function getBlockTextures() {
  if (cachedTextures) return cachedTextures;

  const grassTop = makeTex(101, ({ px, rng }) => {
    fillNoise(px, rng, ['#4fa943', '#5bbd4d', '#45963a', '#66c954', '#3f8a35']);
    for (let i = 0; i < 10; i++) {
      px(Math.floor(rng() * 16), Math.floor(rng() * 16), '#76db63');
    }
  });

  const dirt = makeTex(102, ({ px, rng }) => {
    fillNoise(px, rng, ['#7b563a', '#6d4a30', '#8b6244', '#5f4029', '#835d40']);
    for (let i = 0; i < 12; i++) {
      px(Math.floor(rng() * 16), Math.floor(rng() * 16), '#523622');
    }
  });

  const grassSide = makeTex(103, ({ px, rng }) => {
    fillNoise(px, rng, ['#7b563a', '#6d4a30', '#8b6244', '#5f4029']);
    for (let x = 0; x < 16; x++) {
      const drop = 3 + Math.floor(rng() * 3);
      for (let y = 0; y < drop; y++) {
        const tone = y === 0 ? '#68cb55' : y === drop - 1 ? '#3e8934' : '#52ab44';
        px(x, y, tone);
      }
      if (rng() > 0.45) px(x, drop, '#35742c');
    }
  });

  const stone = makeTex(120, ({ px, rng }) => {
    fillNoise(px, rng, ['#686e73', '#757c82', '#5b6166', '#80878d']);
    for (let y = 2; y < 14; y += 5) {
      px(2 + Math.floor(rng() * 4), y, '#4f5459', 4, 1);
    }
  });

  const obsidian = makeTex(121, ({ px, rng }) => {
    fillNoise(px, rng, ['#181024', '#241738', '#120b1b', '#2e1e47']);
    for (let i = 0; i < 8; i++) {
      px(Math.floor(rng() * 16), Math.floor(rng() * 16), '#4c2d73');
    }
  });

  const oakTop = makeTex(104, ({ px, rng }) => {
    fillNoise(px, rng, ['#b89259', '#aa844c', '#c6a066', '#9c7742']);
    px(1, 1, '#6a4b29', 14, 14);
    px(2, 2, '#9a7141', 12, 12);
    px(4, 4, '#b89259', 8, 8);
    px(6, 6, '#7b5832', 4, 4);
  });

  const oakLogSide = makeTex(122, ({ px, rng }) => {
    fillNoise(px, rng, ['#6d5232', '#5c4327', '#7b5e3a', '#4e3820']);
    for (let x = 1; x < 16; x += 3) {
      px(x, 0, '#44301b', 1, 16);
      px(x + 1, Math.floor(rng() * 6), '#886842', 1, 5);
    }
  });

  const leaves = makeTex(123, ({ px, rng }) => {
    fillNoise(px, rng, ['#2f7d32', '#3d9941', '#266829', '#4db350', '#1e5420']);
    for (let i = 0; i < 16; i++) {
      px(Math.floor(rng() * 16), Math.floor(rng() * 16), '#174019');
    }
  });

  const craftingTop = makeTex(105, ({ px, rng }) => {
    fillNoise(px, rng, ['#b9935a', '#ac864f', '#c7a268']);
    px(1, 1, '#583b21', 14, 14);
    px(2, 2, '#9a7141', 12, 12);
    for (let gx = 0; gx < 3; gx++) {
      for (let gy = 0; gy < 3; gy++) {
        px(3 + gx * 4, 3 + gy * 4, '#5a3a1e', 2, 2);
        px(3 + gx * 4, 3 + gy * 4, '#6f4826', 1, 1);
      }
    }
  });

  const craftingSide = makeTex(106, ({ px, rng }) => {
    fillNoise(px, rng, ['#b28a52', '#a07943', '#bf975d']);
    px(0, 0, '#694726', 16, 2);
    px(0, 14, '#694726', 16, 2);
    px(0, 2, '#694726', 2, 12);
    px(14, 2, '#694726', 2, 12);
    px(4, 4, '#4b5563', 2, 5);
    px(5, 9, '#d97706', 2, 3);
    px(9, 4, '#cbd5e1', 3, 2);
    px(10, 6, '#94a3b8', 1, 6);
    px(9, 11, '#78350f', 3, 1);
  });

  const diamondOre = makeTex(107, ({ px, rng }) => {
    fillNoise(px, rng, ['#575d61', '#656c70', '#4b5155', '#70777c']);
    const clusters = [
      [3, 3], [4, 3], [3, 4], [10, 4], [11, 4], [11, 5],
      [6, 9], [7, 9], [7, 10], [12, 11], [13, 11], [3, 12],
    ];
    for (const [cx, cy] of clusters) {
      px(cx, cy, rng() > 0.35 ? '#7dd3fc' : '#22d3ee');
    }
    px(4, 3, '#e0f2fe');
    px(11, 4, '#e0f2fe');
    px(7, 9, '#bae6fd');
  });

  const emeraldBlock = makeTex(108, ({ px, rng }) => {
    fillNoise(px, rng, ['#20b26b', '#1a9c5c', '#29c87a']);
    px(0, 0, '#137a47', 16, 1);
    px(0, 15, '#137a47', 16, 1);
    px(0, 0, '#137a47', 1, 16);
    px(15, 0, '#137a47', 1, 16);
    px(2, 2, '#6ee7b7', 12, 1);
    px(2, 2, '#6ee7b7', 1, 12);
    px(4, 4, '#a7f3d0', 3, 2);
    px(5, 6, '#34d399', 6, 5);
  });

  const amethystBlock = makeTex(109, ({ px, rng }) => {
    fillNoise(px, rng, ['#7c3aed', '#8b5cf6', '#6d28d9', '#9d74f7']);
    px(2, 2, '#ddd6fe', 2, 2);
    px(4, 4, '#c4b5fd', 3, 1);
    px(9, 6, '#ede9fe', 2, 3);
    px(6, 11, '#c4b5fd', 4, 2);
    px(0, 0, '#4c1d95', 16, 1);
    px(0, 15, '#4c1d95', 16, 1);
  });

  const lampBlock = makeTex(110, ({ px }) => {
    px(0, 0, '#5a3a1e', 16, 16);
    px(1, 1, '#b45309', 14, 14);
    px(2, 2, '#f59e0b', 12, 12);
    px(3, 3, '#fde047', 10, 10);
    px(5, 5, '#fef9c3', 6, 6);
    px(7, 1, '#78350f', 2, 14);
    px(1, 7, '#78350f', 14, 2);
    px(6, 6, '#fef08a', 4, 4);
  });

  const lampOff = makeTex(124, ({ px }) => {
    px(0, 0, '#3e2715', 16, 16);
    px(1, 1, '#583820', 14, 14);
    px(3, 3, '#6d472b', 10, 10);
    px(7, 1, '#2b1b0e', 2, 14);
    px(1, 7, '#2b1b0e', 14, 2);
  });

  const bookshelfSide = makeTex(111, ({ px, rng }) => {
    fillNoise(px, rng, ['#b38c55', '#a37c47']);
    px(0, 0, '#7c5930', 16, 2);
    px(0, 7, '#7c5930', 16, 2);
    px(0, 14, '#7c5930', 16, 2);
    px(1, 2, '#2d1e12', 14, 5);
    px(1, 9, '#2d1e12', 14, 5);
    const spines = ['#ef4444', '#3b82f6', '#10b981', '#f59e0b', '#a855f7', '#e2e8f0'];
    for (let x = 2; x <= 12; x += 2) {
      px(x, 2, spines[Math.floor(rng() * spines.length)], 2, 5);
      px(x, 9, spines[Math.floor(rng() * spines.length)], 2, 5);
    }
  });

  const beaconBlock = makeTex(112, ({ px }) => {
    px(0, 0, '#1e293b', 16, 16);
    px(1, 1, '#334155', 14, 14);
    px(2, 2, '#0f172a', 12, 12);
    px(3, 3, '#0ea5e9', 10, 10);
    px(4, 4, '#3ecf8e', 8, 8);
    px(5, 5, '#a7f3d0', 6, 6);
    px(6, 6, '#ecfeff', 4, 4);
  });

  cachedTextures = {
    grass: { top: grassTop, bottom: dirt, side: grassSide },
    dirt: { top: dirt, bottom: dirt, side: dirt },
    stone: { top: stone, bottom: stone, side: stone },
    obsidian: { top: obsidian, bottom: obsidian, side: obsidian },
    oak_log: { top: oakTop, bottom: oakTop, side: oakLogSide },
    leaves: { top: leaves, bottom: leaves, side: leaves },
    crafting: { top: craftingTop, bottom: oakTop, side: craftingSide },
    diamond: { top: diamondOre, bottom: diamondOre, side: diamondOre },
    emerald: { top: emeraldBlock, bottom: emeraldBlock, side: emeraldBlock },
    amethyst: { top: amethystBlock, bottom: amethystBlock, side: amethystBlock },
    lamp: { top: lampBlock, bottom: lampBlock, side: lampBlock },
    lamp_off: { top: lampOff, bottom: lampOff, side: lampOff },
    bookshelf: { top: oakTop, bottom: oakTop, side: bookshelfSide },
    beacon: { top: beaconBlock, bottom: beaconBlock, side: beaconBlock },
  };
  return cachedTextures;
}

function setCubeTextures(slot, block) {
  const texMap = getBlockTextures();
  const tex = texMap[block] || texMap.grass;
  slot.dataset.block = block;
  slot.style.setProperty('--tex-top', `url("${tex.top}")`);
  slot.style.setProperty('--tex-side', `url("${tex.side}")`);
  slot.style.setProperty('--tex-bottom', `url("${tex.bottom}")`);
}

export function createCubeEl({
  block = 'grass',
  size = 34,
  label = '',
  action = '',
  x = 0,
  y = 0,
  z = 0,
  floatDelay = 0,
  staticPos = false,
  glow = false,
  interactive = false,
} = {}) {
  const wrap = document.createElement(interactive && action ? 'button' : 'div');
  if (wrap.tagName === 'BUTTON') {
    wrap.type = 'button';
    wrap.setAttribute('aria-label', label || action);
  }
  wrap.className = `vx-cube-slot${interactive && action ? ' vx-clickable' : ''}${glow ? ' vx-glow' : ''}${staticPos ? ' vx-grid-block' : ''}`;
  if (action) wrap.dataset.vxAction = action;
  wrap.style.setProperty('--sz', `${size}px`);
  wrap.style.setProperty('--vx-x', `${x}px`);
  wrap.style.setProperty('--vx-y', `${y}px`);
  wrap.style.setProperty('--vx-z', `${z}px`);
  wrap.style.setProperty('--vx-delay', `${floatDelay}s`);
  setCubeTextures(wrap, block);

  wrap.innerHTML = `<div class="vx-cube">
    <i class="vx-face vx-f-front"></i>
    <i class="vx-face vx-f-back"></i>
    <i class="vx-face vx-f-right"></i>
    <i class="vx-face vx-f-left"></i>
    <i class="vx-face vx-f-top"></i>
    <i class="vx-face vx-f-bottom"></i>
  </div>${label ? `<span class="vx-tip">${label}</span>` : ''}`;

  return wrap;
}

function buildSkyIslandBlocks(unit) {
  const g = (gx, gy, gz, block, extra = {}) => ({
    block,
    size: extra.size || unit,
    x: gx * unit,
    y: gy * unit,
    z: gz * unit,
    staticPos: !extra.floatDelay,
    ...extra,
  });

  const blocks = [];
  // 3x3 Grass Plateau (y = 0)
  for (let gx = -1; gx <= 1; gx++) {
    for (let gz = -1; gz <= 1; gz++) {
      blocks.push(g(gx, 0, gz, 'grass'));
    }
  }
  // Tapered Under-Crust with Diamond & Stone (y = +1, y = +2)
  blocks.push(
    g(0, 1, 0, 'dirt'),
    g(1, 1, 0, 'diamond'),
    g(-1, 1, 0, 'stone'),
    g(0, 1, 1, 'stone'),
    g(0, 2, 0, 'emerald'),
  );
  // 3D Oak Tree on back-left (-1, -1)
  blocks.push(
    g(-1, -1, -1, 'oak_log'),
    g(-1, -2, -1, 'oak_log'),
    g(-1, -3, -1, 'leaves'),
    g(0, -3, -1, 'leaves'),
    g(-2, -3, -1, 'leaves'),
    g(-1, -3, 0, 'leaves'),
    g(-1, -4, -1, 'leaves'),
  );
  // Crafting Table & Interactive Redstone Lamp on top plateau
  blocks.push(
    g(1, -1, 1, 'crafting', { label: '工作台方块' }),
    g(-1, -1, 1, 'lamp', {
      label: '点击开关红石灯',
      action: 'toggle-lamp',
      glow: true,
      interactive: true,
    }),
  );
  return blocks;
}

function buildLauncherBlocks(unit) {
  const g = (gx, gy, gz, block, extra = {}) => ({
    block,
    size: extra.size || unit,
    x: gx * unit,
    y: gy * unit,
    z: gz * unit,
    staticPos: !extra.orbit,
    ...extra,
  });

  return [
    // Obsidian & Emerald Beacon Pedestal Base (3x3 at y = +1)
    g(-1, 1, -1, 'obsidian'), g(0, 1, -1, 'obsidian'), g(1, 1, -1, 'obsidian'),
    g(-1, 1, 0, 'obsidian'),  g(0, 1, 0, 'emerald'),   g(1, 1, 0, 'obsidian'),
    g(-1, 1, 1, 'obsidian'),  g(0, 1, 1, 'obsidian'),  g(1, 1, 1, 'obsidian'),
    // Glowing Beacon Core at center
    g(0, 0, 0, 'beacon', { size: unit * 1.12, glow: true, label: '启动信标核心' }),
    // Orbiting mini crystal blocks
    g(-1.45, -1.1, 0.7, 'diamond', { size: unit * 0.65, orbit: true, floatDelay: 0 }),
    g(1.45, -0.95, -0.5, 'emerald', { size: unit * 0.62, orbit: true, floatDelay: 0.9 }),
    g(0.3, -1.45, 1.3, 'amethyst', { size: unit * 0.56, orbit: true, floatDelay: 1.7 }),
  ];
}

export function mountVoxelDiorama(container, { preset = 'skyisland', onBlockClick } = {}) {
  if (!container) return;
  container.innerHTML = '';

  const isIsland = preset === 'skyisland' || preset === 'hero' || preset === 'login';
  const isLauncher = preset === 'launcher';

  const stage = document.createElement('div');
  stage.className = `vx-stage vx-preset-${preset}${isIsland ? ' vx-preset-skyisland' : ''}`;

  const scene = document.createElement('div');
  scene.className = 'vx-scene';

  const island = document.createElement('div');
  island.className = 'vx-island';

  let blocks;
  if (isLauncher) {
    blocks = buildLauncherBlocks(27);
  } else {
    const unit = preset === 'login' ? 32 : 25;
    blocks = buildSkyIslandBlocks(unit);
  }

  for (const item of blocks) {
    island.appendChild(createCubeEl(item));
  }

  if (isLauncher) {
    const beam = document.createElement('div');
    beam.className = 'vx-beacon-beam';
    beam.setAttribute('aria-hidden', 'true');
    scene.appendChild(beam);
  }

  scene.appendChild(island);
  stage.appendChild(scene);

  const hint = document.createElement('div');
  hint.className = 'vx-hint';
  hint.textContent = isLauncher
    ? '3D 信标核心 · 拖拽可观察'
    : '3D 空岛 · 拖拽旋转 360° / 点红石灯';
  stage.appendChild(hint);

  container.appendChild(stage);

  let rotX = isLauncher ? -24 : -21;
  let rotY = isLauncher ? 32 : -36;
  let targetX = rotX;
  let targetY = rotY;
  let dragging = false;
  let startX = 0;
  let startY = 0;
  let dragMoved = 0;
  let lastT = performance.now();
  let rafId = 0;
  let spinSpeed = isLauncher ? 16 : 9;

  container._setLauncherState = (nextState) => {
    stage.dataset.launcherState = nextState || 'not_installed';
    spinSpeed = nextState === 'running' ? 34 : nextState === 'ready' ? 18 : 9;
  };

  const applyTransform = () => {
    island.style.transform = `rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg)`;
  };
  applyTransform();

  const onDown = (e) => {
    if (e.button && e.button !== 0) return;
    dragging = true;
    dragMoved = 0;
    startX = e.clientX;
    startY = e.clientY;
    stage.classList.add('is-dragging');
  };

  const onMove = (e) => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    startX = e.clientX;
    startY = e.clientY;
    dragMoved += Math.abs(dx) + Math.abs(dy);
    targetY += dx * 0.55;
    targetX = Math.max(-52, Math.min(18, targetX - dy * 0.42));
  };

  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    stage.classList.remove('is-dragging');
  };

  stage.addEventListener('pointerdown', onDown);
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp);
  window.addEventListener('pointercancel', onUp);

  stage.addEventListener('click', (e) => {
    if (dragMoved > 8) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    const slot = e.target.closest('[data-vx-action]');
    if (!slot) return;
    slot.classList.remove('vx-bounce');
    void slot.offsetWidth;
    slot.classList.add('vx-bounce');
    if (slot.dataset.vxAction === 'toggle-lamp') {
      const nextLit = slot.dataset.lit === '0' ? '1' : '0';
      slot.dataset.lit = nextLit;
      slot.classList.toggle('vx-glow', nextLit === '1');
      setCubeTextures(slot, nextLit === '1' ? 'lamp' : 'lamp_off');
    }
    onBlockClick?.(slot.dataset.vxAction, slot);
  });

  const tick = (now) => {
    if (!stage.isConnected) {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      return;
    }
    const dt = Math.min(0.05, (now - lastT) / 1000);
    lastT = now;
    if (!dragging && !reducedMotion() && !document.hidden) {
      targetY += dt * spinSpeed;
    }
    rotX += (targetX - rotX) * 0.14;
    rotY += (targetY - rotY) * 0.14;
    applyTransform();
    rafId = requestAnimationFrame(tick);
  };

  if (!reducedMotion()) {
    rafId = requestAnimationFrame(tick);
  }

  return () => {
    cancelAnimationFrame(rafId);
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onUp);
  };
}

export function mountBrandCube(container) {
  if (!container) return;
  const old = container.querySelector('.vx-brand-cube');
  if (old) old.remove();
  const holder = document.createElement('div');
  holder.className = 'vx-brand-cube';
  holder.setAttribute('aria-hidden', 'true');
  holder.appendChild(createCubeEl({ block: 'grass', size: 26, interactive: false, staticPos: true }));
  container.prepend(holder);
}

export function mountHealthCube(container, { grade = 'A', modCount = 0 } = {}) {
  if (!container) return;
  container.innerHTML = '';
  const block = grade === 'S' ? 'beacon' : grade === 'A' ? 'emerald' : grade === 'B' ? 'crafting' : 'lamp';
  const wrap = document.createElement('div');
  wrap.className = `vx-health-core vx-grade-${String(grade || 'A').toLowerCase()}`;
  wrap.title = `3D 核心块 · ${modCount} 个组件 (${grade} 级)`;

  const cube = createCubeEl({
    block,
    size: 44,
    interactive: false,
    staticPos: true,
    glow: grade === 'S' || grade === 'A',
  });
  wrap.appendChild(cube);

  const ring = document.createElement('div');
  ring.className = 'vx-pedestal';
  ring.setAttribute('aria-hidden', 'true');
  wrap.appendChild(ring);

  let boost = 0;
  let rotY = 38;
  wrap.addEventListener('click', () => {
    boost = 360;
  });

  const cubeInner = cube.querySelector('.vx-cube');
  const setRot = () => {
    if (cubeInner) {
      cubeInner.style.transform = `rotateX(-22deg) rotateY(${rotY.toFixed(1)}deg)`;
    }
  };
  setRot();

  if (!reducedMotion()) {
    let last = performance.now();
    const spin = (now) => {
      if (!wrap.isConnected) return;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!document.hidden) {
        const speed = 26 + boost;
        boost *= 0.92;
        if (boost < 1) boost = 0;
        rotY += dt * speed;
        setRot();
      }
      requestAnimationFrame(spin);
    };
    requestAnimationFrame(spin);
  }

  container.appendChild(wrap);
}

export function bindTiltCards(root, selector, maxDeg = 4) {
  if (!root || reducedMotion() || !finePointer()) return;
  root.querySelectorAll(selector).forEach((card) => {
    if (card.dataset.tiltBound) return;
    card.dataset.tiltBound = '1';
    card.classList.add('tilt-card');
    let raf = 0;
    let nextRx = 0;
    let nextRy = 0;
    let nextMx = 50;
    let nextMy = 50;

    const flush = () => {
      raf = 0;
      card.style.setProperty('--rx', `${nextRx.toFixed(2)}deg`);
      card.style.setProperty('--ry', `${nextRy.toFixed(2)}deg`);
      card.style.setProperty('--mx', `${nextMx.toFixed(1)}%`);
      card.style.setProperty('--my', `${nextMy.toFixed(1)}%`);
    };

    card.addEventListener('pointermove', (e) => {
      const rect = card.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const px = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const py = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
      nextMx = px * 100;
      nextMy = py * 100;
      nextRx = (0.5 - py) * maxDeg * 2;
      nextRy = (px - 0.5) * maxDeg * 2;
      if (!raf) raf = requestAnimationFrame(flush);
    });

    card.addEventListener('pointerleave', () => {
      nextRx = 0;
      nextRy = 0;
      if (!raf) raf = requestAnimationFrame(flush);
    });
  });
}

export function bindRangeSliders(root = document) {
  root.querySelectorAll('input[type="range"].mc-slider').forEach((input) => {
    const sync = () => {
      const min = Number(input.min || 0);
      const max = Number(input.max || 100);
      const val = Number(input.value || min);
      const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
      input.style.setProperty('--pct', `${Math.max(0, Math.min(100, pct)).toFixed(2)}%`);
    };
    sync();
    if (!input.dataset.sliderBound) {
      input.dataset.sliderBound = '1';
      input.addEventListener('input', sync);
      input.addEventListener('change', sync);
    }
  });
}

export function mountPixelParticles(container, { count = 24, palette = ['#3ecf8e', '#38bdf8', '#facc15', '#a7f3d0'] } = {}) {
  if (!container || reducedMotion()) return;
  const old = container.querySelector('.vx-particles');
  if (old) old.remove();

  const canvas = document.createElement('canvas');
  canvas.className = 'vx-particles';
  canvas.setAttribute('aria-hidden', 'true');
  container.prepend(canvas);

  const ctx = canvas.getContext('2d');
  const rng = mulberry32(4242);
  const particles = Array.from({ length: count }, () => ({
    x: rng(),
    y: rng(),
    size: 2 + Math.floor(rng() * 4),
    speed: 0.03 + rng() * 0.06,
    drift: (rng() - 0.5) * 0.015,
    alpha: 0.25 + rng() * 0.55,
    phase: rng() * Math.PI * 2,
    color: palette[Math.floor(rng() * palette.length)],
  }));

  let w = 0;
  let h = 0;
  const resize = () => {
    w = canvas.width = Math.max(1, container.clientWidth);
    h = canvas.height = Math.max(1, container.clientHeight);
  };
  resize();

  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
  ro?.observe(container);

  let last = performance.now();
  const draw = (now) => {
    if (!canvas.isConnected) {
      ro?.disconnect();
      return;
    }
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    if (!document.hidden) {
      ctx.clearRect(0, 0, w, h);
      for (const p of particles) {
        p.y -= p.speed * dt;
        p.x += p.drift * dt;
        p.phase += dt * 1.8;
        if (p.y < -0.05) p.y = 1.05;
        if (p.x < 0) p.x = 1;
        if (p.x > 1) p.x = 0;
        const a = p.alpha * (0.65 + 0.35 * Math.sin(p.phase));
        ctx.globalAlpha = a;
        ctx.fillStyle = p.color;
        ctx.fillRect(Math.round(p.x * w), Math.round(p.y * h), p.size, p.size);
      }
      ctx.globalAlpha = 1;
    }
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);
}

export function mountLivingBackdrop() {
  if (document.getElementById('vx-world-bg')) return;
  const canvas = document.createElement('canvas');
  canvas.id = 'vx-world-bg';
  canvas.className = 'vx-world-bg';
  canvas.setAttribute('aria-hidden', 'true');
  canvas.hidden = !getBackdropMotion();
  document.body.prepend(canvas);

  const ctx = canvas.getContext('2d');
  const rng = mulberry32(9021);
  const motes = Array.from({ length: 34 }, () => ({
    x: rng(),
    y: rng(),
    size: 2 + Math.floor(rng() * 4),
    vy: 0.012 + rng() * 0.025,
    vx: (rng() - 0.5) * 0.008,
    phase: rng() * Math.PI * 2,
    depth: 0.4 + rng() * 0.8,
    tone: Math.floor(rng() * 3),
  }));

  let w = 0;
  let h = 0;
  let mx = 0.5;
  let my = 0.5;
  let pmx = 0.5;
  let pmy = 0.5;

  const resize = () => {
    w = canvas.width = Math.max(1, window.innerWidth);
    h = canvas.height = Math.max(1, window.innerHeight);
  };
  resize();
  window.addEventListener('resize', resize, { passive: true });
  window.addEventListener(
    'pointermove',
    (e) => {
      pmx = e.clientX / Math.max(1, window.innerWidth);
      pmy = e.clientY / Math.max(1, window.innerHeight);
    },
    { passive: true },
  );

  const renderFrame = (tSec, dt) => {
    const isDark = getTheme() === 'dark';
    ctx.clearRect(0, 0, w, h);

    mx += (pmx - mx) * 0.05;
    my += (pmy - my) * 0.05;

    // 1. Slow volumetric ambient light clouds
    const orb1X = w * (0.2 + 0.06 * Math.sin(tSec * 0.18) + (mx - 0.5) * 0.04);
    const orb1Y = h * (0.14 + 0.04 * Math.cos(tSec * 0.14));
    const g1 = ctx.createRadialGradient(orb1X, orb1Y, 0, orb1X, orb1Y, w * 0.48);
    g1.addColorStop(0, isDark ? 'rgba(62, 207, 142, 0.13)' : 'rgba(62, 207, 142, 0.16)');
    g1.addColorStop(1, 'transparent');
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, w, h);

    const orb2X = w * (0.82 + 0.05 * Math.cos(tSec * 0.15) - (mx - 0.5) * 0.03);
    const orb2Y = h * (0.24 + 0.06 * Math.sin(tSec * 0.12));
    const g2 = ctx.createRadialGradient(orb2X, orb2Y, 0, orb2X, orb2Y, w * 0.42);
    g2.addColorStop(0, isDark ? 'rgba(56, 189, 248, 0.09)' : 'rgba(56, 189, 248, 0.12)');
    g2.addColorStop(1, 'transparent');
    ctx.fillStyle = g2;
    ctx.fillRect(0, 0, w, h);

    // 2. Subtle receding voxel horizon grid in lower third
    ctx.save();
    ctx.strokeStyle = isDark ? 'rgba(62, 207, 142, 0.055)' : 'rgba(33, 102, 77, 0.06)';
    ctx.lineWidth = 1;
    const horizonY = h * 0.58;
    const vanishX = w * 0.5 + (mx - 0.5) * 60;
    for (let i = -8; i <= 8; i++) {
      ctx.beginPath();
      ctx.moveTo(vanishX + i * 28, horizonY);
      ctx.lineTo(vanishX + i * 190, h + 10);
      ctx.stroke();
    }
    const scrollPhase = (tSec * 0.12) % 1;
    for (let j = 0; j < 7; j++) {
      const k = Math.pow((j + scrollPhase) / 7, 1.85);
      const y = horizonY + k * (h - horizonY);
      ctx.globalAlpha = Math.min(1, k * 1.2);
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
    ctx.restore();

    // 3. Rising pixel fireflies / XP motes
    const colors = isDark
      ? ['#3ecf8e', '#38bdf8', '#facc15']
      : ['#1f8f61', '#0284c7', '#ca8a04'];
    for (const m of motes) {
      if (dt > 0) {
        m.y -= m.vy * dt;
        m.x += m.vx * dt;
        m.phase += dt * 1.6;
        if (m.y < -0.04) m.y = 1.04;
        if (m.x < 0) m.x = 1;
        if (m.x > 1) m.x = 0;
      }
      const px = Math.round(m.x * w + (mx - 0.5) * 28 * m.depth);
      const py = Math.round(m.y * h + (my - 0.5) * 18 * m.depth);
      ctx.globalAlpha = (isDark ? 0.36 : 0.28) * (0.55 + 0.45 * Math.sin(m.phase));
      ctx.fillStyle = colors[m.tone];
      ctx.fillRect(px, py, m.size, m.size);
    }
    ctx.globalAlpha = 1;
  };

  if (reducedMotion()) {
    renderFrame(0, 0);
    return;
  }

  let last = performance.now();
  const loop = (now) => {
    if (!canvas.isConnected) return;
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    if (!document.hidden) {
      renderFrame(now / 1000, dt);
    }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

export function mountTypewriter(el, lines = []) {
  if (!el || !lines.length) return;
  if (reducedMotion()) {
    el.textContent = lines[0];
    return;
  }
  let lineIdx = 0;
  let charIdx = 0;
  let deleting = false;
  let timer = 0;

  const step = () => {
    if (!el.isConnected) return;
    const text = lines[lineIdx] || '';
    if (!deleting) {
      charIdx = Math.min(text.length, charIdx + 1);
      el.textContent = text.slice(0, charIdx);
      if (charIdx >= text.length) {
        deleting = true;
        timer = setTimeout(step, 2600);
        return;
      }
      timer = setTimeout(step, 64);
    } else {
      charIdx = Math.max(0, charIdx - 1);
      el.textContent = text.slice(0, charIdx);
      if (charIdx === 0) {
        deleting = false;
        lineIdx = (lineIdx + 1) % lines.length;
        timer = setTimeout(step, 340);
        return;
      }
      timer = setTimeout(step, 30);
    }
  };
  el.textContent = '';
  timer = setTimeout(step, 240);
  return () => clearTimeout(timer);
}
