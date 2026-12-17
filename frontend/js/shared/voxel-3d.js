import {item} from './items.js';
const THEME_KEY = 'atlas-theme';
const FONT_KEY = 'atlas-font-scale';
const MOTION_KEY = 'atlas-motion';
const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const finePointer = () => window.matchMedia?.('(hover: hover) and (pointer: fine)').matches;

export function getFontScale() {
  try {
    const saved = localStorage.getItem(FONT_KEY);
    if (saved === 'md' || saved === 'lg' || saved === 'xl') return saved;
  } catch {}
  return document.documentElement.dataset.font || 'lg';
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
  document.documentElement.dataset.motion=on?'on':'off';
  const canvas = document.getElementById('vx-world-bg');
  if (canvas) canvas.hidden = !on;
  return on;
}

export function getTheme() {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {}
  return document.documentElement.dataset.theme || 'dark';
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch {}
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = next === 'dark' ? '#16191c' : '#eeeade';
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
  document.querySelectorAll('[data-set-theme]').forEach(btn=>{
    const active=btn.dataset.setTheme===theme;
    btn.classList.toggle('active',active);
    btn.setAttribute('aria-pressed',String(active));
  });
  document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
    const isDark = theme === 'dark';
    btn.dataset.mode = theme;
    btn.setAttribute('aria-pressed', String(!isDark));
    btn.title = isDark ? '切换为日间工坊配色' : '切换为暗夜黑曜石配色';
    btn.innerHTML = item(isDark?'day':'night',20)+`<span class="theme-txt">${isDark?'日间':'暗夜'}</span>`;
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

// Side, top, bottom and optional front. All six faces use the vanilla files.
const textures = {
  grass:['grass_block_side','grass_block_top','dirt'],
  dirt:['dirt'],stone:['stone'],obsidian:['obsidian'],
  oak_log:['oak_log','oak_log_top'],leaves:['oak_leaves'],
  crafting:['crafting_table_side','crafting_table_top','oak_planks','crafting_table_front'],
  diamond:['diamond_ore'],emerald:['emerald_block'],amethyst:['amethyst_block'],
  lamp:['redstone_lamp_on'],lamp_off:['redstone_lamp'],
  beacon:['beacon'],moss:['moss_block'],
};
function setCubeTextures(slot, block) {
  const [side,top=side,bottom=top,front=side]=textures[block]||textures.grass;
  slot.dataset.block=block;
  for(const [face,file] of Object.entries({side,top,bottom,front})){
    slot.style.setProperty('--tex-'+face,`url("/static/vanilla/block/${file}.png")`);
  }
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
  // Irregular turf, exposed ore and a short oak with a staggered crown.
  for(let x=-2;x<=2;x++){
    for(let z=-2;z<=2;z++){
      if(Math.abs(x)+Math.abs(z)>3 || (x===-2&&z===1))continue;
      blocks.push(g(x,0,z,'grass'));
      if(Math.abs(x)+Math.abs(z)<=2 && !(x===0 && z===-2))
        blocks.push(g(x,1,z,x===2||z===2?'diamond':x<0?'dirt':'stone'));
    }
  }
  blocks.push(g(0,2,0,'stone'),g(0,2,1,'stone'),g(-1,2,0,'moss'),g(1,2,0,'emerald'),
    g(-1,-1,-1,'oak_log'),g(-1,-2,-1,'oak_log'),g(-1,-3,-1,'oak_log'));
  for(let x=-2;x<=0;x++){
    for(let z=-2;z<=0;z++){
      const d=Math.abs(x+1)+Math.abs(z+1);
      if(d && !(x===0&&z===0))blocks.push(g(x,-3,z,'leaves'));
      if(d<=1)blocks.push(g(x,-4,z,'leaves'));
    }
  }
  blocks.push(g(1,-1,1,'crafting'),g(-1,-1,1,'lamp',{
    action:'toggle-lamp',label:'红石灯',glow:true,interactive:true,
  }));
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

  const isIsland = preset === 'skyisland' || preset === 'hero';
  const isLauncher = preset === 'launcher';

  const stage = document.createElement('div');
  stage.className = `vx-stage vx-preset-${preset}${isIsland ? ' vx-preset-skyisland' : ''}`;

  const scene = document.createElement('div');
  scene.className = 'vx-scene';

  const island = document.createElement('div');
  island.className = 'vx-island';

  const unit = 27;
  let blocks;
  if (isLauncher) {
    blocks = buildLauncherBlocks(27);
  } else {
    blocks = buildSkyIslandBlocks(unit);
  }

  for (const item of blocks) {
    const cube=createCubeEl(item);
    if(item.action)cube.setAttribute('aria-pressed','true');
    island.appendChild(cube);
  }

  if (isLauncher) {
    const beam = document.createElement('div');
    beam.className = 'vx-beacon-beam';
    beam.setAttribute('aria-hidden', 'true');
    scene.appendChild(beam);
  }

  scene.appendChild(island);
  stage.appendChild(scene);

  if(isIsland){
    for(const [x,z,flower] of [[1,-1,'poppy'],[2,0,'dandelion'],[0,2,'poppy'],[-2,0,'dandelion']]){
      const plant=document.createElement('span');
      plant.className='vx-flower';
      plant.style.cssText=`--sz:${unit}px;--plant:url("/static/vanilla/block/${flower}.png");transform:translate3d(${x*unit}px,${-unit}px,${z*unit}px)`;
      island.appendChild(plant);
    }
  }
  stage.setAttribute('aria-label',isLauncher?'信标':'空岛');
  stage.setAttribute('role','group');
  stage.tabIndex=0;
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
  let spinSpeed = isLauncher ? 16 : 4;

  container._setLauncherState = (nextState) => {
    stage.dataset.launcherState = nextState || 'not_installed';
    spinSpeed = nextState === 'running' ? 34 : nextState === 'ready' ? 18 : 9;
  };

  const applyTransform = () => {
    island.style.transform = `rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg)`;
  };
  applyTransform();

  const rotate=()=>{
    if(reducedMotion()){rotX=targetX;rotY=targetY;applyTransform()}
  };
  stage.onkeydown=e=>{
    if(!['ArrowRight','ArrowLeft'].includes(e.key))return;
    e.preventDefault();
    targetY+=e.key==='ArrowRight'?30:-30;
    rotate();
  };
  const onDown = (e) => {
    if (e.button && e.button !== 0) return;
    const grab = e.target.closest('[data-vx-action]') || stage;
    grab.setPointerCapture(e.pointerId);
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
    rotate();
  };

  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    stage.classList.remove('is-dragging');
  };

  // Stop the automatic turn as soon as the pointer reaches the island.
  // A small target such as the redstone lamp should stay under the pointer.
  stage.addEventListener('pointerenter',()=>{ if(!dragging){targetX=rotX;targetY=rotY;} });
  stage.addEventListener('pointerdown', onDown);
  stage.addEventListener('pointermove', onMove);
  stage.addEventListener('pointerup', onUp);
  stage.addEventListener('pointercancel', onUp);
  stage.addEventListener('lostpointercapture', onUp);

  stage.addEventListener('click', (e) => {
    if (e.detail && dragMoved > 8) {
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
      slot.setAttribute('aria-pressed',String(nextLit==='1'));
      slot.classList.toggle('vx-glow', nextLit === '1');
      setCubeTextures(slot, nextLit === '1' ? 'lamp' : 'lamp_off');
    }
    onBlockClick?.(slot.dataset.vxAction, slot);
  });

  const tick = (now) => {
    if (!stage.isConnected) {
      stage.removeEventListener('pointermove', onMove);
      stage.removeEventListener('pointerup', onUp);
      stage.removeEventListener('pointercancel', onUp);
      return;
    }
    const dt = Math.min(0.05, (now - lastT) / 1000);
    lastT = now;
    if (!dragging && !stage.matches(":hover, :focus-within") && !reducedMotion() && !document.hidden && document.documentElement.dataset.motion!=='off') {
      targetY += dt * spinSpeed;
    }
    if(Math.abs(targetY-rotY)<.01 && Math.abs(targetX-rotX)<.01){rafId=requestAnimationFrame(tick);return}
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
    stage.removeEventListener('pointermove', onMove);
    stage.removeEventListener('pointerup', onUp);
    stage.removeEventListener('pointercancel', onUp);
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
    if (!document.hidden && !reducedMotion() && document.documentElement.dataset.motion!=='off') {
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
  document.documentElement.dataset.motion=canvas.hidden?'off':'on';
  document.body.prepend(canvas);

  const ctx = canvas.getContext('2d');
  const rng = mulberry32(9021);
  const motes = Array.from({ length: 21 }, () => ({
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
    const isDark = document.documentElement.dataset.theme === 'dark';
    ctx.clearRect(0, 0, w, h);

    mx += (pmx - mx) * 0.05;
    my += (pmy - my) * 0.05;

    // 3. Rising pixel fireflies / XP motes
    const colors = isDark
      ? ['#bcdd67', '#a6c7db', '#ffdc86']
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
    if (!document.hidden && !canvas.hidden && !reducedMotion()) {
      renderFrame(now / 1000, dt);
    }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}
