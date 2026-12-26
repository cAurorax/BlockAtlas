import { validationBlock, bindResolution } from './dependency-plan.js';
import { api, esc, openModal, toast } from '../app/player-client.js';

function layout(nodes) {
  const width = 680;
  const placed = new Map();
  if (nodes.length <= 2 || nodes.length > 9) {
    const cols = Math.min(nodes.length, 5);
    nodes.forEach((node, i) => placed.set(node.slug, {
      x: width / 2 + (i % cols - (cols - 1) / 2) * 130,
      y: 66 + Math.floor(i / cols) * 120,
    }));
    return { width, height: Math.ceil(nodes.length / cols) * 120 + 22, placed };
  }
  const height = 430;
  const cx = width / 2, cy = height / 2 - 6;
  const radius = Math.min(width, height) / 2 - 74;
  nodes.forEach((node, index) => {
    const angle = -Math.PI / 2 + (index * 2 * Math.PI) / Math.max(nodes.length, 1);
    placed.set(node.slug, {
      x: cx + radius * Math.cos(angle),
      y: cy + radius * Math.sin(angle),
    });
  });
  return { width, height, placed };
}

function nodeState(node, draftConflicts) {
  const pair = draftConflicts.some((e) => e.a === node.slug || e.b === node.slug);
  if (pair) return 'bad';
  if (node.in_draft) return 'draft';
  return 'idle';
}

function render(graph, nodes, focus) {
  if (!nodes.length) return '<p class="hint">暂无 Mod 可在图中显示。可切换到全部资源查看已知冲突与依赖。</p>';
  const { width, height, placed } = layout(nodes);
  const parts = [];
  const related = new Set(focus?.members || []);
  const touches = e => related.has(e.a) || related.has(e.b);
  for (const edge of graph.deps) {
    const a = placed.get(edge.a), b = placed.get(edge.b);
    const mismatch = graph.validation?.issues.some(row => row.kind === 'version' && row.source === edge.a && row.target === edge.b) ||
      focus?.mismatches.some(e => e.a === edge.a && e.b === edge.b);
    if (a && b) parts.push(`<line class="edge edge-dep${mismatch ? ' mismatch' : touches(edge) ? ' related' : ''}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`);
  }
  for (const edge of graph.edges) {
    const a = placed.get(edge.a), b = placed.get(edge.b);
    if (a && b) {
      const hot = touches(edge) || graph.draft_conflicts.some((e) => e.a === edge.a && e.b === edge.b);
      parts.push(`<line class="edge edge-bad${hot ? ' hot' : ''}" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`);
    }
  }
  for (const node of nodes) {
    const p = placed.get(node.slug);
    if (!p) continue;
    const state = nodeState(node, graph.draft_conflicts);
    const clip = `clip-${node.slug.replace(/[^a-z0-9-]/gi, '')}`;
    const icon = node.icon
      ? `<clipPath id="${clip}"><circle r="23"/></clipPath>
         <image href="${esc(node.icon)}" x="-23" y="-23" width="46" height="46" clip-path="url(#${clip})" preserveAspectRatio="xMidYMid slice"/>`
      : `<circle r="23" class="node-letter-bg"/><text class="node-letter" y="5">${esc(node.title.slice(0, 1))}</text>`;
    parts.push(
      `<g class="node ${state}${focus?.slug===node.slug ? ' resource-focus' : related.has(node.slug) && !node.in_draft ? ' pending-dep' : ''}" data-slug="${esc(node.slug)}" transform="translate(${p.x},${p.y})" tabindex="0" role="button" aria-label="${esc(node.title)}">
         <circle r="30" class="node-halo"/>
         ${icon}
         <text class="node-label" y="44">${esc(node.title.length > 14 ? node.title.slice(0, 13) + '…' : node.title)}</text>
       </g>`,
    );
  }
  return `<svg class="conflict-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="模组冲突与依赖关系图">
    ${parts.join('')}
  </svg>`;
}

function summaryBlock(graph, catalog) {
  const { summary } = graph;
  const chips = catalog ? [
    ['全库冲突声明', summary.conflicts, summary.conflicts ? 'warn' : ''],
    ['全库冲突簇', summary.clusters, summary.clusters ? 'warn' : ''],
  ] : [
    ['加入风险', summary.risks, summary.risks ? 'warn' : ''],
  ];
  chips.unshift(
    ['草稿内冲突', Math.max(summary.draft_conflicts, graph.validation?.issues.filter(row => row.severity === 'error').length || 0), summary.draft_conflicts || graph.validation?.status === 'blocked' ? 'bad' : 'ok'],
  );
  return `<div class="conflict-summary">${chips
    .map(([label, value, tone]) => `<span class="chip ${tone}">${label} <b>${value}</b></span>`)
    .join('')}</div>`;
}

function issuesBlock(graph, catalog) {
  const rows = [];
  for (const edge of graph.draft_conflicts) {
    rows.push(`<li class="issue bad">
      <b>${esc(edge.a_title)} × ${esc(edge.b_title)}</b>
      <small>两个都在当前草稿里，游戏启动大概率崩溃。</small>
      <span class="issue-actions">
        <button class="small" data-keep="${esc(edge.a)}" data-drop="${esc(edge.b)}">保留 ${esc(edge.a_title)}</button>
        <button class="small ghost" data-keep="${esc(edge.b)}" data-drop="${esc(edge.a)}">保留 ${esc(edge.b_title)}</button>
      </span></li>`);
  }
  for (const risk of graph.risks) {
    rows.push(`<li class="issue warn">
      <b>${esc(risk.title)}</b>
      <small>再把它加进草稿就会和 ${esc(risk.with_title)} 冲突。</small></li>`);
  }
  if (!rows.length && graph.validation?.status === 'blocked') return '';
  if (!rows.length) {
    const pairs = catalog ? graph.edges.map((e) => `${esc(e.a_title)} × ${esc(e.b_title)}`) : [];
    rows.push(
      pairs.length
        ? `<li class="issue warn"><b>草稿内没有冲突</b>
             <small>资源库里的互斥组合：${pairs.join('、')}。加入草稿时请避免同时选择。</small></li>`
        : '<li class="issue ok">当前草稿没有已知冲突。</li>',
    );
  }
  return `<ul class="issue-list">${rows.join('')}</ul>`;
}

export function loadConflictGraph(focus) {
  return api('/conflicts' + (focus ? '?focus=' + encodeURIComponent(focus) : ''));
}

export async function openConflictGraph({ onChanged, focus, graph = null } = {}) {
  graph ||= await loadConflictGraph(focus);
  showGraph(graph, graph.focus ? 'resource' : 'draft', onChanged);
}

// Both the detail page and dialog compare the same temporary set against the draft.
export function resourceRelations(graph) {
  const {slug, members, warning, mismatches} = graph.focus;
  const byId = new Map(graph.nodes.map(n => [n.slug, n]));
  const related = new Set(members);
  const draft = graph.nodes.filter(n => n.in_draft);
  const rawMembers = members.map(id => byId.get(id));
  const missingMember = rawMembers.some(n => !n);
  const nodes = [...rawMembers.filter(Boolean), ...draft.filter(n => !related.has(n.slug))];
  const included = id => related.has(id) || byId.get(id)?.in_draft;
  const conflicts = graph.edges.filter(e => included(e.a) && included(e.b) &&
    (related.has(e.a) || related.has(e.b)));
  const deps = rawMembers.slice(1).filter(Boolean);
  const reverse = draft.filter(n => n.required.includes(slug));
  const satisfied = deps.filter(n => n.in_draft && !n.missing && !mismatches.some(e => e.b === n.slug));
  const pending = deps.filter(n => !n.in_draft && !n.missing);
  const incomplete = Boolean(warning || missingMember || nodes.some(n => n.missing));
  return {resource: byId.get(slug) || {slug, title: slug, in_draft: Boolean(graph.draft_mods?.includes(slug))}, nodes, conflicts, deps, reverse, satisfied, pending, incomplete};
}

function comparison(graph, relations) {
  const {slug, warning, mismatches} = graph.focus;
  const {resource, nodes, conflicts, deps, reverse, satisfied, pending, incomplete} = relations;
  const title = id => esc(nodes.find(n => n.slug === id)?.title || id);
  const row = (label, items) => items.length ?
    `<div><b>${label}</b>${items.map(n => title(n.slug)).join('、')}</div>` : '';
  const problems = [
    ...conflicts.map(e => title(e.a) + ' 与 ' + title(e.b) + ' 声明冲突'),
    ...mismatches.map(e => title(e.a) + ' 需要其他版本的 ' + title(e.b)),
  ];
  const independent = !deps.length && !reverse.length && !problems.length;
  return `<section class="resource-compare" aria-live="polite">
    <h3>${title(slug)} <small>${resource.in_draft ? '已在草稿' : '未加入草稿'}</small></h3>
    ${warning ? `<p class="warn">未能完整读取依赖关系。${esc(warning)}</p>` : ''}
    ${row('已满足', satisfied)}
    ${row('待补前置', pending)}
    ${row('草稿中依赖它的 Mod', reverse)}
    ${problems.map(text => `<p class="bad-text">${text}</p>`).join('')}
    ${!problems.length && !incomplete ? `<p class="hint">${independent ? '与当前草稿没有已声明的依赖或冲突。' : '未发现与当前草稿的声明冲突。'}</p>` : ''}
  </section>`;
}

function showGraph(graph, scope, onChanged, status = '') {
  const catalog = scope === 'catalog';
  // Only resource comparisons have version mismatches. Other scopes have no focus.
  const focus = scope === 'resource' ? graph.focus : null;
  const draft = graph.nodes.filter((node) => node.in_draft);
  const relations = focus && resourceRelations(graph);
  const nodes = focus ? relations.nodes : catalog ? graph.nodes : draft;
  const missing = nodes.filter((node) => node.missing);
  openModal(
    '依赖与冲突',
    `<div class="conflict-scopes" role="group" aria-label="图谱范围">
       ${graph.focus ? `<button class="small ${focus ? '' : 'ghost'}" data-graph-scope="resource" aria-pressed="${!!focus}">与草稿对比</button>` : ''}
       <button class="small ${scope==='draft' ? '' : 'ghost'}" data-graph-scope="draft" aria-pressed="${scope==='draft'}">当前草稿 · ${draft.length}</button>
       <button class="small ${catalog ? '' : 'ghost'}" data-graph-scope="catalog" aria-pressed="${catalog}">全部资源 · ${graph.nodes.length}</button>
       <button class="small ghost" id="refresh-conflicts">刷新</button>
     </div>
     ${focus ? comparison(graph, relations) : summaryBlock(graph, catalog)}
     <p class="hint">${focus ? '金色为当前资源，绿色为草稿组件，蓝圈为待补前置，红线为冲突或版本不符。' : '绿色为草稿组件，红色为草稿内冲突。'}${catalog ? '灰色为未加入的组件，红色虚线为已声明的互斥关系。' : ''}虚线为必需依赖。图中已省略 Fabric API。</p>
     ${missing.length ? `<p class="hint">缺少资源信息，无法完整判断兼容性：${missing.map(n => esc(n.slug)).join('、')}</p>` : ''}
     ${!focus && !catalog ? validationBlock(graph.validation) : ''}
     <div class="conflict-canvas">${render(graph, nodes, focus)}</div>
     <div class="conflict-detail" id="conflict-detail" aria-live="polite" ${nodes.length ? '' : 'hidden'}><p class="hint">${esc(status || '点一个节点查看版本、依赖与冲突。')}</p></div>
     ${focus && !graph.draft_conflicts.length ? '' : issuesBlock(graph, catalog)}
`,
  );
  const modal = document.querySelector('#modal');
  modal.scrollTop = 0;
  const detail = modal.querySelector('#conflict-detail');
  modal.querySelectorAll('[data-graph-scope]').forEach((button) => {
    if (button.dataset.graphScope !== scope) button.onclick = () => showGraph(graph, button.dataset.graphScope, onChanged);
  });
  let updating = false;
  async function update(endpoint, body) {
    if (updating) return;
    updating = true;
    const buttons = modal.querySelectorAll('button:not(#close-modal)');
    buttons.forEach((button) => { button.disabled = true; });
    try {
      const result = endpoint && await api(endpoint, { method: 'POST', body });
      const next = await loadConflictGraph(graph.focus?.slug);
      await onChanged?.(next.draft_mods, next);
      if (detail.isConnected && modal.open) {
        const message = result?.last;
        showGraph(next, scope, onChanged, message);
      }
    } catch (error) {
      toast(error.message);
    } finally {
      updating = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  }
  modal.querySelector('#refresh-conflicts').onclick = () => update();
  bindResolution(modal, update);
  modal.querySelectorAll('.node').forEach((node) => {
    const show = () => {
      if (updating) return;
      const info = graph.nodes.find((n) => n.slug === node.dataset.slug);
      if (!info) return;
      const req = info.required.length
        ? info.required.map((s) => graph.nodes.find((n) => n.slug === s)?.title || s).join('、')
        : '无';
      const detailRows = info.conflicts_detail || [];
      const con = detailRows.length
        ? detailRows
            .map((c) => `${esc(c.title)}<small>（${c.declared_by_me ? '本方声明' : '对方声明'}）</small>`)
            .join('、')
        : '无';
      const drafting = detailRows.filter(
        (c) => graph.nodes.find((n) => n.slug === c.slug)?.in_draft,
      );
      const force =
        !info.preview_only && !info.in_draft && drafting.length
          ? `<p class="hint">草稿里已有 ${drafting.map((c) => esc(c.title)).join('、')}。</p>
             <button class="small ghost" data-force="${esc(info.slug)}">仍然加入（会构成冲突）</button>`
          : '';
      const reverse = draft.filter(n => n.required.includes(info.slug)).map(n => esc(n.title));
      detail.innerHTML = `<h4>${esc(info.title)}</h4>
        <p><small>${esc(info.version || '')}</small></p>
        ${info.missing ? '<p>该资源的版本资料不完整。</p>' : `<p>必需依赖：${esc(req)}</p>`}
        ${reverse.length ? `<p>草稿中依赖它的 Mod：${reverse.join('、')}</p>` : ''}
        <p>声明冲突：<b class="${detailRows.length ? 'bad-text' : ''}">${con}</b></p>
        <p>当前草稿：${info.in_draft ? '已包含' : '未包含'}</p>
        ${force}
        ${info.source ? `<p><a href="${esc(info.source)}" target="_blank" rel="noopener">来源 ↗</a></p>` : ''}`;
      detail.querySelector('[data-force]')?.addEventListener('click', () => update('/conflicts/force', { slug: info.slug }));
    };
    if (node.dataset.slug === focus?.slug && !status) show();
    node.addEventListener('click', show);
    node.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); show(); }
    });
  });
  modal.querySelectorAll('[data-keep]').forEach((button) => {
    button.onclick = () => update('/conflicts/resolve', { keep: button.dataset.keep, drop: button.dataset.drop });
  });
}
