const esc = (v) =>
  String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function layoutTree(nodes, rootId) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const children = new Map();
  for (const n of nodes) {
    if (n.parent_vid && byId.has(n.parent_vid)) {
      if (!children.has(n.parent_vid)) children.set(n.parent_vid, []);
      children.get(n.parent_vid).push(n.id);
    }
  }

  const depths = new Map();
  const levels = [];
  const queue = [[rootId, 0]];
  const seen = new Set();
  while (queue.length) {
    const [id, depth] = queue.shift();
    if (seen.has(id) || !byId.has(id)) continue;
    seen.add(id);
    depths.set(id, depth);
    if (!levels[depth]) levels[depth] = [];
    levels[depth].push(id);
    for (const cid of children.get(id) || []) {
      queue.push([cid, depth + 1]);
    }
  }
  for (const n of nodes) {
    if (!seen.has(n.id)) {
      const d = levels.length;
      if (!levels[d]) levels[d] = [];
      levels[d].push(n.id);
    }
  }

  const nodeW = 196;
  const nodeH = 74;
  const gapX = 28;
  const gapY = 56;
  const maxCols = Math.max(1, ...levels.map((l) => l.length));
  const width = Math.max(540, maxCols * nodeW + (maxCols + 1) * gapX);
  const height = Math.max(220, levels.length * nodeH + (levels.length + 1) * gapY);

  const pos = new Map();
  levels.forEach((row, depth) => {
    const totalRowW = row.length * nodeW + (row.length - 1) * gapX;
    const startX = (width - totalRowW) / 2;
    const y = gapY + depth * (nodeH + gapY);
    row.forEach((id, idx) => {
      pos.set(id, { x: startX + idx * (nodeW + gapX), y, w: nodeW, h: nodeH });
    });
  });

  return { pos, width, height, byId };
}

export function renderForkTree(container, treeData, { api, toast, onDerive, onOpenPost }) {
  if (!container) return;
  const nodes = treeData?.nodes || [];
  if (!nodes.length) {
    container.innerHTML = '<div class="empty">暂无可展示的整合包演化谱系</div>';
    return;
  }

  const { pos, width, height, byId } = layoutTree(nodes, treeData.root_id || nodes[0].id);
  let selectedId = treeData.current_id && byId.has(treeData.current_id) ? treeData.current_id : nodes[0].id;
  let compareTarget = null;

  function ancestorSet(id) {
    const set = new Set();
    let cur = id;
    let guard = 0;
    while (cur && byId.has(cur) && guard++ < 40) {
      set.add(cur);
      cur = byId.get(cur).parent_vid;
    }
    return set;
  }

  function paint() {
    const chain = ancestorSet(selectedId);
    const edgesSvg = nodes
      .filter((n) => n.parent_vid && pos.has(n.parent_vid) && pos.has(n.id))
      .map((n) => {
        const p = pos.get(n.parent_vid);
        const c = pos.get(n.id);
        const x1 = p.x + p.w / 2;
        const y1 = p.y + p.h;
        const x2 = c.x + c.w / 2;
        const y2 = c.y;
        const my = (y1 + y2) / 2;
        const hot = chain.has(n.id) && chain.has(n.parent_vid);
        return `<path d="M ${x1} ${y1} C ${x1} ${my}, ${x2} ${my}, ${x2} ${y2}" class="tree-edge ${hot ? 'hot' : ''}" />`;
      })
      .join('');

    const nodesHtml = nodes
      .map((n) => {
        const box = pos.get(n.id);
        const active = n.id === selectedId;
        const current = n.id === treeData.current_id;
        const inChain = chain.has(n.id);
        const rateTxt = n.trials?.total ? `${n.trials.pass_rate}% 通过` : '待实测';
        const rateTone = !n.trials?.total ? 'neutral' : n.trials.pass_rate >= 75 ? 'good' : 'warn';
        return `<g class="tree-node ${active ? 'active' : ''} ${current ? 'current' : ''} ${inChain ? 'chain' : ''}" data-tree-node="${n.id}" tabindex="0" role="button" aria-label="${esc(n.author)} v${n.rev}">
          <rect x="${box.x}" y="${box.y}" width="${box.w}" height="${box.h}" rx="12" class="tree-card-bg" />
          <foreignObject x="${box.x}" y="${box.y}" width="${box.w}" height="${box.h}">
            <div xmlns="http://www.w3.org/1999/xhtml" class="tree-node-inner">
              <div class="tree-node-top">
                <span class="tree-author">${esc(n.author)}</span>
                <span class="tree-rev">v${esc(n.rev)}${current ? ' · 当前' : ''}</span>
              </div>
              <div class="tree-node-title">${esc(n.title)}</div>
              <div class="tree-node-meta">
                <span>${esc(n.mod_count)} Mod</span>
                <span class="tree-rate ${rateTone}">${esc(rateTxt)}</span>
              </div>
            </div>
          </foreignObject>
        </g>`;
      })
      .join('');

    const sel = byId.get(selectedId);
    const addedChips = (sel.diff_from_parent?.added || []).map((t) => `<span class="diff-pill add">＋ ${esc(t)}</span>`).join('');
    const removedChips = (sel.diff_from_parent?.removed || []).map((t) => `<span class="diff-pill del">－ ${esc(t)}</span>`).join('');
    const diffLine = sel.parent_vid
      ? (addedChips || removedChips ? `<div class="tree-diff-chips">${addedChips}${removedChips}</div>` : '<small class="hint">相对父版本无组件增删</small>')
      : '<small class="hint">🌿 社区初始根版本（Origin Root）</small>';

    const compareOptions = nodes
      .filter((n) => n.id !== selectedId)
      .map((n) => `<option value="${n.id}" ${compareTarget === n.id ? 'selected' : ''}>${esc(n.author)} · v${n.rev} (${esc(n.title)})</option>`)
      .join('');

    container.innerHTML = `<div class="tree-stage">
      <div class="tree-canvas-wrap">
        <svg viewBox="0 0 ${width} ${height}" class="tree-svg" role="img" aria-label="整合包派生演化树">
          ${edgesSvg}
          ${nodesHtml}
        </svg>
      </div>
      <div class="tree-inspector">
        <div class="tree-insp-head">
          <div>
            <small>NODE #${esc(sel.id)} · ${esc(sel.author)} · v${esc(sel.rev)}</small>
            <h4>${esc(sel.title)}</h4>
          </div>
          <div class="tree-insp-actions">
            <button type="button" class="small ghost" data-tree-post="${sel.pid}">原帖 ↗</button>
            <button type="button" class="small" data-tree-derive="${sel.pid}/${sel.id}">基于此版派生</button>
          </div>
        </div>
        <div class="tree-insp-diff">
          <b>相对父版本改动：</b>
          ${diffLine}
        </div>
        <div class="tree-insp-mods">
          ${(sel.mods || []).map((m) => `<span class="tree-mod-tag">${esc(m.title)} <small>${esc(m.version)}</small></span>`).join('')}
        </div>
        ${
          nodes.length > 1
            ? `<div class="tree-compare-bar">
                <label>与其它节点对比差异：</label>
                <select id="tree-compare-select"><option value="">选择要对比的版本节点…</option>${compareOptions}</select>
                <button type="button" class="small ghost" id="tree-compare-go">对比</button>
              </div>
              <div id="tree-compare-out"></div>`
            : ''
        }
      </div>
    </div>`;

    container.querySelectorAll('[data-tree-node]').forEach((el) => {
      const pick = () => {
        selectedId = Number(el.dataset.treeNode);
        compareTarget = null;
        paint();
      };
      el.onclick = pick;
      el.onkeydown = (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          pick();
        }
      };
    });

    container.querySelector('[data-tree-post]')?.addEventListener('click', () => onOpenPost?.(sel.pid));
    container.querySelector('[data-tree-derive]')?.addEventListener('click', async (e) => {
      e.target.disabled = true;
      try {
        await api(`/posts/${sel.pid}/packs/${sel.id}/derive`, { method: 'POST' });
        toast(`已派生「${sel.title} · v${sel.rev}」到我的草稿`);
        onDerive?.();
      } catch (err) {
        toast(err.message);
        e.target.disabled = false;
      }
    });

    const cmpBtn = container.querySelector('#tree-compare-go');
    const cmpSel = container.querySelector('#tree-compare-select');
    const cmpOut = container.querySelector('#tree-compare-out');
    if (cmpBtn && cmpSel && cmpOut) {
      cmpBtn.onclick = async () => {
        const targetId = Number(cmpSel.value);
        if (!targetId) return;
        compareTarget = targetId;
        cmpBtn.disabled = true;
        try {
          const res = await api(`/packs/compare?a=${selectedId}&b=${targetId}`);
          cmpOut.innerHTML = `<div class="tree-diff-grid">
            <div class="diff-col">
              <h4>仅 ${esc(res.a.author)} v${res.a.rev} 有 (${res.only_a.length})</h4>
              ${res.only_a.map((m) => `<span class="diff-pill add">${esc(m.title)}</span>`).join('') || '<small class="hint">无独有组件</small>'}
            </div>
            <div class="diff-col">
              <h4>仅 ${esc(res.b.author)} v${res.b.rev} 有 (${res.only_b.length})</h4>
              ${res.only_b.map((m) => `<span class="diff-pill del">${esc(m.title)}</span>`).join('') || '<small class="hint">无独有组件</small>'}
            </div>
          </div>`;
        } catch (err) {
          toast(err.message);
        } finally {
          cmpBtn.disabled = false;
        }
      };
    }
  }

  paint();
}

export async function openCommunityTreeModal({ api, toast, navigate }) {
  let dialog = document.querySelector('#community-tree-dialog');
  if (!dialog) {
    dialog = document.createElement('dialog');
    dialog.id = 'community-tree-dialog';
    dialog.className = 'pack-sheet tree-modal';
    document.body.appendChild(dialog);
  }
  dialog.innerHTML = `<div class="modal-head"><div><small>PACK LINEAGE / FORK TREE</small><h2>社区整合包演化图谱</h2></div><button type="button" data-close aria-label="关闭">×</button></div><div id="community-tree-body"><p class="hint">正在加载整合包血缘树…</p></div>`;
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  if (!dialog.open) dialog.showModal();

  try {
    const data = await api('/packs/tree');
    const trees = data.trees || [];
    const body = dialog.querySelector('#community-tree-body');
    if (!trees.length) {
      body.innerHTML = '<div class="empty">社区还没有带版本记录的整合包</div>';
      return;
    }
    let idx = 0;
    const renderCurrent = () => {
      const selector = trees.length > 1
        ? `<div class="tree-switcher">${trees
            .map(
              (t, i) => `<button type="button" class="small ${i === idx ? '' : 'ghost'}" data-tree-pick="${i}">${esc(t.nodes[0]?.title || '根整包')} (${t.total_nodes} 代)</button>`,
            )
            .join('')}</div>`
        : '';
      body.innerHTML = `${selector}<div id="community-tree-stage"></div>`;
      body.querySelectorAll('[data-tree-pick]').forEach((b) => {
        b.onclick = () => {
          idx = Number(b.dataset.treePick);
          renderCurrent();
        };
      });
      renderForkTree(body.querySelector('#community-tree-stage'), trees[idx], {
        api,
        toast,
        onDerive: () => {
          dialog.close();
          navigate('bench');
        },
        onOpenPost: (pid) => {
          dialog.close();
          location.hash = `post/${pid}`;
        },
      });
    };
    renderCurrent();
  } catch (err) {
    dialog.querySelector('#community-tree-body').innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}
