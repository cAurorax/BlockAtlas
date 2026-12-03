import { mountHealthCube } from './voxel-3d.js';

function radarSvg(dimensions) {
  const cx = 170;
  const cy = 128;
  const maxR = 70;
  const count = dimensions.length || 5;

  function point(index, ratio) {
    const angle = -Math.PI / 2 + (index * 2 * Math.PI) / count;
    return [cx + maxR * ratio * Math.cos(angle), cy + maxR * ratio * Math.sin(angle)];
  }

  const rings = [0.25, 0.5, 0.75, 1.0].map((r) => {
    const pts = dimensions.map((_, i) => point(i, r).map((v) => v.toFixed(1)).join(',')).join(' ');
    return `<polygon points="${pts}" class="radar-ring" />`;
  });

  const axes = dimensions.map((_, i) => {
    const [x, y] = point(i, 1.0);
    return `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="radar-axis" />`;
  });

  const dataPts = dimensions
    .map((d, i) => point(i, Math.max(0.08, Number(d.score || 0) / 100)).map((v) => v.toFixed(1)).join(','))
    .join(' ');

  const dots = dimensions.map((d, i) => {
    const [x, y] = point(i, Math.max(0.08, Number(d.score || 0) / 100));
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.2" class="radar-dot" />`;
  });

  const labels = dimensions.map((d, i) => {
    const [x, y] = point(i, 1.22);
    const anchor = Math.abs(x - cx) < 10 ? 'middle' : x > cx ? 'start' : 'end';
    const dy = y > cy + 20 ? 7 : y < cy - 20 ? -3 : 3;
    return `<text x="${x.toFixed(1)}" y="${(y + dy).toFixed(1)}" text-anchor="${anchor}" class="radar-label">${d.label}</text>`;
  });

  return `<svg viewBox="0 0 340 250" class="health-radar" role="img" aria-label="整合包五维健康雷达图">
    <defs>
      <linearGradient id="health-poly-grad" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#64d38b" stop-opacity="0.58" />
        <stop offset="100%" stop-color="#2ea36f" stop-opacity="0.28" />
      </linearGradient>
    </defs>
    ${rings.join('')}
    ${axes.join('')}
    <polygon points="${dataPts}" fill="url(#health-poly-grad)" class="radar-area" />
    ${dots.join('')}
    ${labels.join('')}
  </svg>`;
}

export async function renderHealthDashboard(host, { api, toast, esc, onReload, onOpenConflicts, onGotoLaunch }) {
  if (!host) return;
  let data;
  try {
    data = await api('/pack/health');
  } catch {
    host.innerHTML = '';
    return;
  }
  if (!host.isConnected) return;

  const gradeTone = { S: 'grade-s', A: 'grade-a', B: 'grade-b', C: 'grade-c' }[data.grade] || 'grade-a';
  const radius = 38;
  const circ = 2 * Math.PI * radius;
  const dash = circ * (1 - Math.max(0, Math.min(100, Number(data.score || 0))) / 100);
  const stats = data.stats || {};

  const dimsHtml = (data.dimensions || [])
    .map((d) => {
      const val = Number(d.score || 0);
      const barTone = val >= 85 ? 'good' : val >= 65 ? 'mid' : 'low';
      return `<div class="health-bar-tile">
        <div class="health-bar-meta"><span>${esc(d.label)}</span><b>${val}</b></div>
        <div class="health-bar-track"><i class="${barTone}" style="width:${val}%"></i></div>
      </div>`;
    })
    .join('');

  const telemetryHtml = `<div class="health-telemetry">
    <div class="health-kpi"><small>推荐内存</small><b>${esc(stats.recommended_mb ?? 2048)} MB</b></div>
    <div class="health-kpi"><small>缺失依赖</small><b class="${stats.missing_deps ? 'warn' : 'ok'}">${esc(stats.missing_deps ?? 0)} 项</b></div>
    <div class="health-kpi"><small>声明冲突</small><b class="${stats.conflict_pairs ? 'bad' : 'ok'}">${esc(stats.conflict_pairs ?? 0)} 组</b></div>
    <div class="health-kpi"><small>目录同步</small><b class="${stats.synced ? 'ok' : 'warn'}">${stats.synced ? '已同步' : '待同步'}</b></div>
  </div>`;

  const issuesHtml = (data.issues || []).length
    ? data.issues
        .map(
          (issue, idx) => `<div class="health-issue ${esc(issue.severity)}">
            <div class="health-issue-copy">
              <strong>${esc(issue.title)}</strong>
              <small>${esc(issue.detail)}</small>
            </div>
            ${
              issue.fix
                ? `<button type="button" class="small health-fix-btn" data-health-fix="${idx}">${esc(issue.fix.label)}</button>`
                : ''
            }
          </div>`,
        )
        .join('')
    : '<div class="health-all-good">✨ 五维指标全部健康，当前整合包可直接导出或启动游玩！</div>';

  const hasAutoFixable = (data.issues || []).some((i) =>
    ['fix_deps', 'add_perf', 'auto_memory'].includes(i?.fix?.action),
  );

  host.innerHTML = `<section class="health-card" aria-label="整合包健康体检仪表盘">
    <div class="health-left">
      <div class="health-score-head">
        <div class="health-ring ${gradeTone}">
          <svg viewBox="0 0 96 96">
            <circle cx="48" cy="48" r="${radius}" class="ring-bg" />
            <circle cx="48" cy="48" r="${radius}" class="ring-fg" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${dash.toFixed(2)}" />
          </svg>
          <div class="ring-center">
            <b>${esc(data.score)}</b>
            <span>${esc(data.grade)} 级</span>
          </div>
        </div>
        <div class="health-verdict">
          <small>PACK HEALTH / 综合体检</small>
          <h3>整合包健康度 · ${esc(data.mod_count)} 个组件</h3>
          <p>${esc(data.verdict)}</p>
        </div>
        <div class="health-cube-slot" aria-label="整合包 3D 核心方块"></div>
      </div>
      ${radarSvg(data.dimensions || [])}
    </div>
    <div class="health-right">
      <div class="health-bars">${dimsHtml}</div>
      ${telemetryHtml}
      <div class="health-issues-box">
        <div class="health-issues-head">
          <div>
            <span>诊断建议与一键优化</span>
            <small>自动核查依赖 · 冲突 · 启动环境 · 社区实测</small>
          </div>
          <button type="button" class="small health-optimize-btn" id="health-optimize-all" ${hasAutoFixable ? '' : 'title="当前草稿配置已是最优"'}>✨ 一键优化</button>
        </div>
        <div class="health-issues">${issuesHtml}</div>
      </div>
    </div>
  </section>`;

  mountHealthCube(host.querySelector('.health-cube-slot'), {
    grade: data.grade,
    modCount: data.mod_count,
  });

  const optBtn = host.querySelector('#health-optimize-all');
  if (optBtn) {
    optBtn.onclick = async () => {
      optBtn.disabled = true;
      try {
        const res = await api('/pack/health/fix', { method: 'POST', body: { action: 'optimize_all' } });
        toast(res.message || '已完成一键优化');
        await onReload?.();
      } catch (err) {
        toast(err.message);
        optBtn.disabled = false;
      }
    };
  }

  host.querySelectorAll('[data-health-fix]').forEach((btn) => {
    btn.onclick = async () => {
      const issue = (data.issues || [])[Number(btn.dataset.healthFix)];
      const action = issue?.fix?.action;
      if (!action) return;
      if (action === 'open_conflicts') {
        onOpenConflicts?.();
        return;
      }
      if (action === 'goto_launch') {
        onGotoLaunch?.();
        return;
      }
      btn.disabled = true;
      try {
        const res = await api('/pack/health/fix', { method: 'POST', body: { action } });
        toast(res.message || '已完成优化');
        await onReload?.();
      } catch (err) {
        toast(err.message);
        btn.disabled = false;
      }
    };
  });
}
