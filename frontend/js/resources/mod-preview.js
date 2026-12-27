import { addWithDependencies } from '../packs/dependency-plan.js';
import { loadConflictGraph, resourceRelations } from '../packs/conflicts.js';
import {resourceSelection} from '../assistant/assistant-picker.js';
import { resourceImage, showDescription } from './resource-images.js';
import { createCubeEl } from '../shared/voxel-3d.js';
import {item as sprite} from '../shared/items.js';
import {favoriteButton, updateFavorite} from './library-items.js';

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
        note: '鼠标悬停在物品上，按 R 查看配方，按 U 查看用途。',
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
        note: '同一场景下的渲染效果对比。',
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

// Project-specific screenshots must never be inferred from a shared category.
const projectScenes = new Map([
  ['fallingtree', 'tree'], ['jei', 'recipe'], ['appleskin', 'hunger'],
  ['iris', 'shader'], ['sodium', 'performance'], ['xaeros-minimap', 'map'],
  ['fabric-api', 'foundation'],
]);

function safeIcon(icon) {
  const value = icon || '';
  return /^(\/static\/|https:\/\/cdn\.modrinth\.com\/)/.test(value) ? resourceImage(value) : '';
}

function cachedItem(slug) {
  try {
    const selected = JSON.parse(sessionStorage.getItem('atlas-current-mod') || 'null');
    sessionStorage.removeItem('atlas-current-mod');
    return selected?.slug === slug ? selected : null;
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

function mountQuote(page,modSlug,ask,toast){
  const button=document.createElement('button');
  button.type='button';
  button.className='small mp-quote';
  button.textContent='引用问 AI';
  button.hidden=true;
  page.append(button);
  const update=()=>{
    const selection=window.getSelection();
    const anchor=selection.anchorNode?.nodeType===1?selection.anchorNode:selection.anchorNode?.parentElement;
    const area=anchor?.closest('.mp-desc,.mp-prose[data-ready]');
    const quote=selection.toString().trim();
    button.hidden=!quote||!area||!page.contains(area)||!area.contains(selection.focusNode);
    if(button.hidden)return;
    const rect=selection.getRangeAt(0).getBoundingClientRect();
    button.style.left=Math.max(8,Math.min(innerWidth-button.offsetWidth-8,rect.left))+'px';
    button.style.top=Math.max(8,Math.min(innerHeight-button.offsetHeight-8,rect.bottom+6))+'px';
    button.onclick=()=>{
      button.hidden=true;
      try{ask(resourceSelection(page,{modSlug},quote))}
      catch(error){toast(error.message)}
    };
  };
  button.onmousedown=e=>e.preventDefault();
  page.addEventListener('pointerup',e=>{if(e.target!==button)setTimeout(update,0)});
  page.addEventListener('keyup',update);
  page.addEventListener('pointerdown',e=>{if(e.target!==button)button.hidden=true});
  page.addEventListener('focusout',e=>{if(e.target===button)button.hidden=true});
}

export async function modPreviewView(slug, { ask, api, esc, toast, navigate, onConflicts }) {
  const target = document.querySelector('#content');
  if (!target) return;
  const key = decodeURIComponent(slug || '');
  const path = '/library/' + encodeURIComponent(key);
  const fetchProject = () => api(path + '/project').catch(() => null);
  const project = fetchProject();
  const [library, pack, cached, bookmarks] = await Promise.all([
    api('/library').catch(() => []),
    api('/pack').catch(() => ({ mods: [] })),
    Promise.resolve(cachedItem(key)),
    api('/bookmarks').catch(()=>[]),
  ]);
  const local = library.find(row=>row.slug===key);
  const fetchVersion = () => api(path + '/availability').catch(() => null);
  const versionCheck = local ? null : fetchVersion();
  let item = local ? {...cached,...local} : cached || await project;
  if (!item) {
    const search = await api('/library/search?' + new URLSearchParams({ q: key, limit: 12 })).catch(() => null);
    item = search?.items?.find((row) => row.slug === key);
  }
  item = item || { slug: key, title: key, description: '', version: '', source: '', icon: '' };

  const notes = local
    ? await api('/library/' + encodeURIComponent(key) + '/notes').catch(() => null)
    : null;
  if (!target.isConnected) return;
  const scene = SCENES[projectScenes.get(key)] || SCENES.core;
  const title = item.title || key;
  const icon = safeIcon(item.icon);
  let mediaItems = scene.media || (scene.key === 'core'
    ? [{ type: 'icon', src: icon, label: icon ? '项目图标' : title, note: '' }]
    : null);
  const isMedia = !!mediaItems;
  const source = /^https:\/\//.test(item.source || '') ? esc(item.source) : 'https://modrinth.com/mod/' + encodeURIComponent(key);
  const managed = key === 'fabric-api';
  const inDraft = (pack.mods || []).includes(key);
  const noteRows = (notes?.notes || []).slice(0, 3);
  const version = item.version || (local ? '1.20.1 / Fabric' : '正在检查 1.20.1 / Fabric 版本…');

  target.innerHTML = `<section class="mp-page" data-resource-version="${esc(item.version||'')}">
    <div class="mp-nav">
      <button type="button" class="small ghost" id="mp-back">${sprite('library',20)}<span>返回资源库</span></button>
      <span class="mp-crumb">${esc(title)}</span>
      ${source ? `<a class="mp-source" href="${source}" target="_blank" rel="noopener">原始页面 ↗</a>` : ''}
    </div>
    <div class="mp-grid">
      <section class="mp-stage-card">
        <div class="mp-stage mp-scene-${scene.key}${isMedia ? ' mp-media-mode' : ''}" id="mp-stage" aria-label="${esc(title)} 的功能预览">
          ${isMedia ? '<div class="mp-media" id="mp-media"></div>' : '<div class="mp-scene"><div class="mp-island" id="mp-island"></div></div>'}
          ${isMedia ? '' : '<div class="mp-beam" aria-hidden="true"></div>'}
          ${isMedia?'':'<div class="mp-overlay" id="mp-overlay"></div>'}
        </div>
        <div class="mp-controls">
          <div class="mp-caption" aria-live="polite"><b id="mp-status">${esc(scene.intro)}</b><span id="mp-note"></span></div>
          <div class="mp-flip" ${mediaItems?.length === 1 ? 'hidden' : ''}>
            ${isMedia ? '<button type="button" class="small ghost" id="mp-prev">上一张</button>' : ''}
            <button type="button" class="mp-demo-btn small" id="mp-demo">${isMedia?'下一张':'演示功能'}</button>
          </div>
        </div>
      </section>
      <aside class="mp-info">
        <div class="mp-hero">
          ${icon ? `<img src="${esc(icon)}" alt="">` : `<span class="mp-letter">${esc(title.slice(0, 1))}</span>`}
          <div><span class="mc-pill">${esc(scene.key==='core'?'Mod':scene.name)}</span><h1>${esc(title)}</h1><p>${esc(version)}</p></div>
        </div>
        <p class="mp-desc">${esc(item.description || '暂无项目描述。')}</p>
        <div class="mp-meta">
          ${managed ? '<span>基础组件</span><b class="ok">随游戏自动安装</b>' : `<span>草稿状态</span><b class="${inDraft ? 'ok' : ''}">${inDraft ? '已在草稿中' : '尚未加入'}</b>`}
        </div>
        <div class="mp-section" data-relations aria-live="polite" ${managed?'hidden':''}>
          <h2>${sprite('link',18)}与当前草稿的关系</h2>
          <div class="mp-chips">正在核对依赖与冲突…</div>
        </div>
        <div class="mp-section"><h2>${sprite('draft',18)}玩家实测</h2>${noteRows.length ? noteRows.map((n) => `<p class="mp-note"><b>${esc(n.nickname || '玩家')} · ${esc(n.result || '')}</b><small>${esc(n.version || '')}</small><br>${esc(n.note || '')}</p>`).join('') : '<p class="mp-empty">还没有玩家提交实测记录。</p>'}</div>
        <div class="mp-actions">
          ${managed?'':`<button type="button" id="mp-add" ${inDraft || !local ? 'disabled' : ''}>${inDraft ? '已在草稿' : '加入草稿'}</button>`}
          ${favoriteButton(key,bookmarks.includes(key),'data-mp-save',esc)}
          <button type="button" class="ghost" id="mp-conflicts">依赖与冲突</button>
        </div>
      </aside>
    </div>
    <section class="mp-project" aria-labelledby="mp-project-title">
      <header><h2 id="mp-project-title">${sprite('book',21)}资源介绍</h2>
        <a href="https://modrinth.com/mod/${encodeURIComponent(key)}" target="_blank" rel="noopener noreferrer">Modrinth ↗</a>
      </header>
      <div class="mp-prose" aria-busy="true">正在读取介绍…</div>
    </section>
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
  let step = -1, frame = 0;
  const showStep = () => {
    if (isMedia) {
      step = (step + 1) % mediaItems.length;
      const shot = mediaItems[step];
      const count = mediaItems.length > 1 ? `${step+1} / ${mediaItems.length} · ` : '';
      const current = ++frame;
      const note = target.querySelector('#mp-note');
      const display = figure => {
        media.replaceChildren(figure);
        status.textContent = count + shot.label;
        note.textContent = shot.note || '';
      };
      const figure = document.createElement('figure');
      figure.className = 'mp-shot ' + (shot.type || 'gallery');
      if (!shot.src) {
        figure.innerHTML = sprite('mod',72);
        display(figure);
        return;
      }
      const image = new Image();
      image.alt = shot.label;
      image.referrerPolicy = 'no-referrer';
      figure.append(image);
      if (shot.type) {
        // Local previews and project icons are also the gallery's placeholder.
        if (shot.type === 'icon') {
          figure.innerHTML = sprite('mod',72);
          image.onload = () => figure.replaceChildren(image);
        }
        display(figure);
      } else {
        note.textContent = '正在载入图库…';
        image.onload = () => {
          if (!media.isConnected || current !== frame) return;
          display(figure);
          if (shot.full && shot.full !== shot.src) {
            const full = new Image();
            full.alt = image.alt;
            full.referrerPolicy = 'no-referrer';
            full.onload = () => {
              if (figure.isConnected && current === frame) figure.replaceChildren(full);
            };
            full.src = resourceImage(shot.full, 'preview');
          }
        };
        image.onerror = () => {
          if (media.isConnected && current === frame) note.textContent = '这张图片暂时无法加载';
        };
      }
      image.src = resourceImage(shot.src, 'preview');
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
  if (isMedia) {
    showStep();
    const prev=target.querySelector('#mp-prev');
    if(prev){
      prev.onclick=()=>{step=(step-2+mediaItems.length)%mediaItems.length;showStep()};
      stage.tabIndex=0;
      stage.setAttribute('role','group');
      stage.onkeydown=e=>{
        if(!['ArrowRight','ArrowLeft'].includes(e.key))return;
        e.preventDefault();
        if(e.key==='ArrowRight')showStep();else prev.click();
      };
    }
  } else mountStage(stage, island, showStep);
  const page = target.querySelector('.mp-page');
  page.dataset.projectSlug = key;
  if(ask)mountQuote(page,key,ask,toast);
  const add = page.querySelector('#mp-add');
  const prose = page.querySelector('.mp-prose');
  const showProject = data => {
    if (!page.isConnected) return;
    prose.setAttribute('aria-busy','false');
    if (!data) {
      prose.innerHTML = '<p>暂时无法读取 Modrinth 介绍。<button type="button" class="small ghost">重试</button></p>';
      prose.querySelector('button').onclick = () => {
        prose.setAttribute('aria-busy','true');
        prose.textContent = '正在读取介绍…';
        fetchProject().then(showProject);
      };
      return;
    }
    prose.dataset.ready='';
    // Only the server's allowlisted Markdown renderer produces body_html.
    if (data.body_html) showDescription(prose, data.body_html);
    else prose.textContent = data.description || '作者暂未填写资源介绍。';
    if (scene.key !== 'core' || !data.gallery?.length) return;
    mediaItems = data.gallery;
    page.querySelector('.mp-flip').hidden = mediaItems.length < 2;
    step = -1;
    showStep();
  };
  project.then(showProject);
  const relations = page.querySelector('[data-relations]');
  const compare = page.querySelector('#mp-conflicts');
  let pendingGraph, adding = false;
  function showRelations(graph) {
    if (!page.isConnected || !graph.focus) return;
    const {resource, satisfied, pending, reverse, conflicts, incomplete} = resourceRelations(graph);
    const chips = [];
    const chip = (text, tone = '') => chips.push(`<span class="${tone}">${esc(text)}</span>`);
    if (!adding && add && resource) {
      const status = page.querySelector('.mp-meta b');
      add.disabled = resource.in_draft;
      add.textContent = resource.in_draft ? '已在草稿' : '加入草稿';
      status.textContent = resource.in_draft ? '已在草稿中' : '尚未加入';
      status.classList.toggle('ok', resource.in_draft);
    }
    for (const dep of satisfied) chip(dep.title + ' · 已满足', 'ok');
    for (const dep of pending) chip(dep.title + ' · 待补前置');
    for (const node of reverse) chip(node.title + ' 依赖此项');
    for (const edge of conflicts) chip(edge.a_title + ' 与 ' + edge.b_title + ' 冲突', 'bad');
    for (const edge of graph.focus.mismatches) {
      const targetName =
        graph.nodes.find((n) => n.slug === edge.b)?.title ||
        (edge.b === 'fabric-api' ? 'Fabric API' : edge.b);
      chip(targetName + ' · 版本不符', 'bad');
    }
    if (incomplete) chip('资料不完整，请打开关系图核对');
    if (!chips.length) chip('暂无已声明的依赖或冲突');
    relations.querySelector('.mp-chips').innerHTML = chips.join('');
  }
  function readGraph() {
    if (pendingGraph) return pendingGraph;
    const request = loadConflictGraph(key);
    pendingGraph = request;
    request.then(graph => {
      if (pendingGraph === request) showRelations(graph);
    }, () => {
      if (pendingGraph === request) relations.querySelector('.mp-chips').textContent = '关系查询失败，点击「依赖与冲突」重试。';
    }).finally(() => { if (pendingGraph === request) pendingGraph = null; });
    return request;
  }
  if (!managed && (local || inDraft)) readGraph();
  if (!managed && !local && !inDraft) compare.disabled = true;
  const showVersion = result => {
    if (!page.isConnected) return;
    const versionLabel = page.querySelector('.mp-hero p');
    if (!result?.availability) {
      relations.hidden = true;
      versionLabel.innerHTML = '版本查询失败 <button type="button" class="small ghost">重试</button>';
      versionLabel.querySelector('button').onclick = () => {
        versionLabel.textContent = '正在检查 1.20.1 / Fabric 版本…';
        fetchVersion().then(showVersion);
      };
      return;
    }
    const {availability, display_version} = result;
    const preview = availability === 'preview';
    const blocked = preview || availability === 'incompatible';
    const version = display_version ? ' · ' + display_version : '';
    versionLabel.textContent = '1.20.1 / Fabric' + version;
    if (preview) page.querySelector('.mc-pill').textContent = '预览版';
    if (add && !inDraft) {
      add.disabled = blocked;
      if (blocked) {
        page.querySelector('.mp-meta b').textContent = preview ? '仅有预览版，可收藏' : '暂无兼容版本，可收藏';
        add.title = '加入草稿需要适配 1.20.1 / Fabric 的正式版';
        page.querySelector('#mp-conflicts').hidden = true;
      }
    }
    compare.disabled = false;
    relations.hidden = managed || (blocked && !inDraft);
    if (!managed && !blocked && !inDraft) readGraph();
    if (display_version) page.dataset.resourceVersion = display_version;
  };
  if (versionCheck) versionCheck.then(showVersion);
  const favorite=target.querySelector('[data-mp-save]');
  favorite.onclick=async()=>{
    favorite.disabled=true;
    try {
      const response=await api('/library/'+encodeURIComponent(key)+'/bookmark',{method:'PUT'});
      updateFavorite(favorite,response.saved);
      toast(response.saved ? '已加入「我的收藏」' : '已取消收藏');
    } catch(error){toast(error.message)}
    finally {favorite.disabled=false}
  };

  target.querySelector('#mp-back').onclick = () => {
    if(history.state?.returnToLibrary){ history.back(); return; }
    const from = history.state?.libraryPage;
    navigate(['libraryDraft','librarySaved'].includes(from) ? from : 'library');
  };
  compare.onclick = async () => {
    if (managed) return onConflicts().catch(error => toast(error.message));
    compare.disabled = true;
    compare.textContent = '正在核对…';
    try {
      const graph = await readGraph();
      if (page.isConnected) await onConflicts({graph, onChanged: (_, next) => showRelations(next)});
    } catch (error) {
      toast(error.message);
    } finally {
      compare.disabled = false;
      compare.textContent = '依赖与冲突';
    }
  };
  if (!add) return;
  add.onclick = async (event) => {
    const button = event.currentTarget;
    const original = button.textContent;
    button.disabled = true;
    adding = true;
    compare.disabled = true;
    button.textContent = '解析依赖中…';
    try {
      const result = await addWithDependencies(key);
      if (!result) { button.disabled = false; button.textContent = original; return; }
      button.textContent = '已在草稿';
      pendingGraph = null;
      readGraph();
      const draftStatus = button.closest('.mp-info').querySelector('.mp-meta b');
      draftStatus.textContent = '已在草稿中';
      draftStatus.classList.add('ok');
      toast(result.auto_deps?.length ? `已加入 ${result.added}（补齐依赖：${result.auto_deps.join('、')}）` : result.last || '已加入草稿');
    } catch (error) {
      button.disabled = false;
      button.textContent = original;
      toast(error.message);
    } finally {
      adding = false;
      compare.disabled = false;
    }
  };
}
