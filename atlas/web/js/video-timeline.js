const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

export function fmtSec(sec) {
  const n = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(n / 60);
  const s = n % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function postMarkers(post) {
  if (Array.isArray(post?.mod_markers) && post.mod_markers.length) {
    return [...post.mod_markers]
      .filter((m) => m && m.mod_slug)
      .map((m) => ({
        second: Math.max(0, Number(m.second) || 0),
        mod_slug: String(m.mod_slug),
        label: String(m.label || m.title || m.mod_slug),
        title: String(m.title || m.mod_slug),
        description: String(m.description || ''),
        icon: String(m.icon || ''),
        version: String(m.version || ''),
      }))
      .sort((a, b) => a.second - b.second);
  }
  if (post?.mod_slug) {
    return [{
      second: Math.max(0, Number(post.effect_second) || 0),
      mod_slug: String(post.mod_slug),
      label: String(post.mod_slug),
      title: String(post.mod_slug),
      description: '',
      icon: '',
      version: '',
    }];
  }
  return [];
}

const PIN_TONES = ['emerald', 'diamond', 'gold', 'amethyst'];

export function videoTimelineMarkup(post, videoUrl, { detail = false, poster = '' } = {}) {
  const markers = postMarkers(post);
  const maxSec = markers.length ? Math.max(...markers.map((m) => m.second)) : 0;
  const fallbackDur = Math.max(12, maxSec + 3);
  const uniqueSlugs = [...new Set(markers.map((m) => m.mod_slug))];

  const pinsHtml = markers
    .map((m, idx) => {
      const pct = Math.min(98, Math.max(2, (m.second / fallbackDur) * 100));
      const tone = PIN_TONES[idx % PIN_TONES.length];
      return `<button type="button" class="vt-pin vt-tone-${tone}" data-vt-idx="${idx}" data-vt-sec="${m.second}" style="left:${pct.toFixed(2)}%" title="${fmtSec(m.second)} · ${esc(m.title)}（${esc(m.label)}）" aria-label="跳到 ${fmtSec(m.second)} ${esc(m.title)}"><span class="vt-pin-dot"></span></button>`;
    })
    .join('');

  const capsulesHtml = markers
    .map((m, idx) => {
      const tone = PIN_TONES[idx % PIN_TONES.length];
      const iconHtml = m.icon ? `<img class="vt-cap-ico" src="${esc(m.icon)}" alt="" loading="lazy">` : '';
      const subLabel = m.label && m.label !== m.title ? ` · ${esc(m.label)}` : '';
      return `<div class="vt-capsule vt-tone-${tone}" data-vt-idx="${idx}"><button type="button" class="vt-cap-seek" data-vt-seek="${idx}" title="点击跳至 ${fmtSec(m.second)} 播放"><span class="vt-cap-time">▶ ${fmtSec(m.second)}</span>${iconHtml}<span class="vt-cap-name">${esc(m.title)}${subLabel}</span></button><button type="button" class="vt-cap-add" data-vt-add="${esc(m.mod_slug)}" title="把 ${esc(m.title)} 加入我的整合包草稿" aria-label="加入 ${esc(m.title)}">＋</button></div>`;
    })
    .join('');

  const collectAllHtml = uniqueSlugs.length >= 2
    ? `<button type="button" class="vt-collect-all" data-vt-collect-all="${esc(uniqueSlugs.join(','))}" title="一键将本视频涉及的全部组件加入整合包草稿">＋ 一键全收 (${uniqueSlugs.length})</button>`
    : '';

  return `<div class="vt-player ${detail ? 'is-detail' : 'is-feed'}" data-vt-post="${post.id}" data-vt-markers="${esc(JSON.stringify(markers))}">
    <div class="vt-stage">
      <video controls playsinline preload="metadata" ${poster ? `poster="${esc(poster)}"` : ''} src="${esc(videoUrl)}"></video>
      <div class="vt-overlay" hidden aria-live="polite">
        <div class="vt-ov-head">
          <div class="vt-ov-brand">
            <img class="vt-ov-icon" src="" alt="" hidden>
            <div>
              <div class="vt-ov-meta"><span class="vt-ov-time">00:00</span><span class="vt-ov-tag">画面玩法</span></div>
              <strong class="vt-ov-title"></strong>
            </div>
          </div>
          <button type="button" class="vt-ov-close" aria-label="暂时收起浮窗" title="暂时收起">×</button>
        </div>
        <p class="vt-ov-note"></p>
        <div class="vt-ov-actions">
          <button type="button" class="small vt-ov-add">＋ 收进草稿</button>
          <button type="button" class="small ghost vt-ov-bench" hidden>去工作台 ↗</button>
        </div>
      </div>
    </div>
    <div class="vt-rail">
      <div class="vt-track" role="slider" aria-label="视频玩法时间轴" tabindex="0">
        <div class="vt-progress"></div>
        ${pinsHtml}
      </div>
      <span class="vt-clock" aria-label="当前时间"><b class="vt-cur">00:00</b> / <span class="vt-dur">${fmtSec(fallbackDur)}</span></span>
    </div>
    <div class="vt-capsules-wrap">
      <div class="vt-capsules">${capsulesHtml}</div>
      ${collectAllHtml}
    </div>
  </div>`;
}

export function mountVideoTimelines(root, { api, toast, navigate }) {
  if (!root) return;
  const addedSlugs = new Set();

  async function addSlugToDraft(slug, btn) {
    if (!slug) return;
    const orig = btn ? btn.textContent : '';
    if (btn) {
      btn.disabled = true;
      btn.textContent = '…';
    }
    try {
      await api('/pack/action', { method: 'POST', body: { op: 'add', value: slug } });
      addedSlugs.add(slug);
      root.querySelectorAll(`[data-vt-add="${CSS.escape(slug)}"]`).forEach((b) => {
        b.textContent = '✓';
        b.classList.add('is-added');
      });
      if (btn && btn.classList.contains('vt-ov-add')) {
        btn.textContent = '已收进草稿 ✓';
        btn.classList.add('is-added');
      }
      toast(`已将 ${slug} 收进整合包草稿`);
    } catch (err) {
      if (btn) {
        btn.disabled = false;
        btn.textContent = orig;
      }
      toast(err.message);
    }
  }

  root.querySelectorAll('.vt-player').forEach((player) => {
    if (player.dataset.vtBound === '1') return;
    player.dataset.vtBound = '1';

    let markers = [];
    try {
      markers = JSON.parse(player.dataset.vtMarkers || '[]');
    } catch {
      markers = [];
    }
    if (!markers.length) return;

    const video = player.querySelector('video');
    const track = player.querySelector('.vt-track');
    const progress = player.querySelector('.vt-progress');
    const curLabel = player.querySelector('.vt-cur');
    const durLabel = player.querySelector('.vt-dur');
    const overlay = player.querySelector('.vt-overlay');
    const ovIcon = player.querySelector('.vt-ov-icon');
    const ovTime = player.querySelector('.vt-ov-time');
    const ovTitle = player.querySelector('.vt-ov-title');
    const ovNote = player.querySelector('.vt-ov-note');
    const ovAdd = player.querySelector('.vt-ov-add');
    const ovBench = player.querySelector('.vt-ov-bench');
    const ovClose = player.querySelector('.vt-ov-close');
    const pins = [...player.querySelectorAll('.vt-pin')];
    const capsules = [...player.querySelectorAll('.vt-capsule')];

    let duration = Math.max(12, Math.max(...markers.map((m) => m.second)) + 3);
    let activeIdx = -1;
    let dismissedKey = null;

    const layoutPins = () => {
      const safeDur = Math.max(1, duration);
      pins.forEach((pin) => {
        const sec = Number(pin.dataset.vtSec || 0);
        const pct = Math.min(98, Math.max(2, (sec / safeDur) * 100));
        pin.style.left = `${pct.toFixed(2)}%`;
      });
    };

    const showOverlay = (idx) => {
      if (idx < 0 || idx >= markers.length) {
        overlay.hidden = true;
        overlay.classList.remove('is-visible');
        return;
      }
      const m = markers[idx];
      const key = `${idx}:${m.mod_slug}`;
      if (dismissedKey === key) return;

      if (m.icon) {
        ovIcon.src = m.icon;
        ovIcon.hidden = false;
      } else {
        ovIcon.hidden = true;
      }
      ovTime.textContent = fmtSec(m.second);
      ovTitle.textContent = m.title;
      const noteText = m.label && m.label !== m.title
        ? `${m.label}${m.description ? ` · ${m.description}` : ''}`
        : (m.description || '点击按钮可直接把该玩法加进自己的整合包草稿');
      ovNote.textContent = noteText;
      ovAdd.dataset.slug = m.mod_slug;
      const already = addedSlugs.has(m.mod_slug);
      ovAdd.disabled = false;
      ovAdd.classList.toggle('is-added', already);
      ovAdd.textContent = already ? '已收进草稿 ✓' : '＋ 收进草稿';
      if (ovBench) ovBench.hidden = !already;

      overlay.hidden = false;
      requestAnimationFrame(() => overlay.classList.add('is-visible'));
    };

    const findActiveMarker = (t) => {
      for (let i = markers.length - 1; i >= 0; i -= 1) {
        const m = markers[i];
        const nextStart = i + 1 < markers.length ? markers[i + 1].second : duration + 1;
        const winEnd = Math.min(nextStart, m.second + 4.5);
        if (t >= Math.max(0, m.second - 0.15) && t < winEnd) {
          return i;
        }
      }
      return -1;
    };

    const syncAtTime = (t, forceIdx = null) => {
      const safeDur = Math.max(1, duration);
      const pct = Math.min(100, Math.max(0, (t / safeDur) * 100));
      if (progress) progress.style.width = `${pct.toFixed(2)}%`;
      if (curLabel) curLabel.textContent = fmtSec(t);

      const nextIdx = forceIdx !== null ? forceIdx : findActiveMarker(t);
      if (nextIdx !== activeIdx) {
        activeIdx = nextIdx;
        if (activeIdx === -1) dismissedKey = null;
        pins.forEach((p, i) => p.classList.toggle('is-active', i === activeIdx));
        capsules.forEach((c, i) => c.classList.toggle('is-active', i === activeIdx));
        showOverlay(activeIdx);
      }
    };

    const jumpToMarker = (idx) => {
      const m = markers[idx];
      if (!m) return;
      dismissedKey = null;
      const targetTime = Math.min(Math.max(0, m.second), Math.max(0, (video.duration || duration) - 0.1));
      try {
        video.currentTime = targetTime;
      } catch {}
      activeIdx = -1;
      syncAtTime(targetTime, idx);
      video.play().catch(() => {});
    };

    video.addEventListener('loadedmetadata', () => {
      if (Number.isFinite(video.duration) && video.duration > 0) {
        duration = video.duration;
        if (durLabel) durLabel.textContent = fmtSec(duration);
        layoutPins();
      }
    });
    video.addEventListener('timeupdate', () => syncAtTime(video.currentTime || 0));
    video.addEventListener('seeked', () => syncAtTime(video.currentTime || 0));

    track?.addEventListener('click', (e) => {
      if (e.target.closest('.vt-pin')) return;
      const rect = track.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / Math.max(1, rect.width)));
      const t = ratio * duration;
      try {
        video.currentTime = t;
      } catch {}
      syncAtTime(t);
    });

    pins.forEach((pin) => {
      pin.addEventListener('click', (e) => {
        e.stopPropagation();
        jumpToMarker(Number(pin.dataset.vtIdx));
      });
    });

    player.querySelectorAll('[data-vt-seek]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        jumpToMarker(Number(btn.dataset.vtSeek));
      });
    });

    player.querySelectorAll('[data-vt-add]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        await addSlugToDraft(btn.dataset.vtAdd, btn);
        if (ovBench && ovAdd?.dataset.slug === btn.dataset.vtAdd) ovBench.hidden = false;
      });
    });

    ovAdd?.addEventListener('click', async (e) => {
      e.stopPropagation();
      const slug = ovAdd.dataset.slug;
      await addSlugToDraft(slug, ovAdd);
      if (ovBench && addedSlugs.has(slug)) ovBench.hidden = false;
    });

    ovBench?.addEventListener('click', (e) => {
      e.stopPropagation();
      navigate('bench');
    });

    ovClose?.addEventListener('click', (e) => {
      e.stopPropagation();
      if (activeIdx >= 0 && markers[activeIdx]) {
        dismissedKey = `${activeIdx}:${markers[activeIdx].mod_slug}`;
      }
      overlay.classList.remove('is-visible');
      overlay.hidden = true;
    });

    const collectBtn = player.querySelector('[data-vt-collect-all]');
    collectBtn?.addEventListener('click', async (e) => {
      e.stopPropagation();
      const slugs = (collectBtn.dataset.vtCollectAll || '').split(',').filter(Boolean);
      if (!slugs.length) return;
      collectBtn.disabled = true;
      const orig = collectBtn.textContent;
      collectBtn.textContent = '收集中…';
      let addedCount = 0;
      try {
        for (const slug of slugs) {
          await api('/pack/action', { method: 'POST', body: { op: 'add', value: slug } });
          addedSlugs.add(slug);
          addedCount += 1;
        }
        collectBtn.textContent = `已全部收进草稿 (${addedCount}) ✓`;
        collectBtn.classList.add('is-added');
        player.querySelectorAll('[data-vt-add]').forEach((b) => {
          b.textContent = '✓';
          b.classList.add('is-added');
        });
        toast(`已将 ${addedCount} 个视频玩法组件全部加入整合包草稿`);
      } catch (err) {
        collectBtn.disabled = false;
        collectBtn.textContent = orig;
        toast(err.message);
      }
    });

    layoutPins();
  });
}

export function mountMarkerEditor(container, { mods, initialMarkers, getVideoEl, esc: escapeFn = esc, toast }) {
  let markers = [...(initialMarkers || [])].sort((a, b) => a.second - b.second);
  const modBySlug = Object.fromEntries((mods || []).map((m) => [m.slug, m]));

  container.innerHTML = `<div class="marker-editor">
    <div class="me-head">
      <label>视频玩法时间点标记（支持多个锚点）</label>
      <small class="hint">播到对应秒数时会自动弹出 Mod 推荐卡</small>
    </div>
    <div id="marker-list" class="me-list"></div>
    <div class="me-controls">
      <div class="me-sec-group">
        <input id="marker-sec" type="number" min="0" max="86400" value="0" aria-label="时间点秒数" title="时间点（秒）">
        <button type="button" class="small ghost" id="marker-grab" title="读取上方预览视频当前播放秒数">📍 标记当前秒</button>
      </div>
      <select id="marker-mod" aria-label="选择关联 Mod">
        <option value="">选择要标记的 Mod…</option>
        ${(mods || []).map((m) => `<option value="${escapeFn(m.slug)}">${escapeFn(m.title)}</option>`).join('')}
      </select>
      <input id="marker-label" type="text" maxlength="40" placeholder="玩法简述（选填，如：连锁伐木）" aria-label="玩法简述">
      <button type="button" class="small" id="marker-add">＋ 添加锚点</button>
    </div>
  </div>`;

  const listEl = container.querySelector('#marker-list');
  const secEl = container.querySelector('#marker-sec');
  const modEl = container.querySelector('#marker-mod');
  const labelEl = container.querySelector('#marker-label');

  const renderList = () => {
    markers.sort((a, b) => a.second - b.second);
    if (!markers.length) {
      listEl.innerHTML = '<p class="hint me-empty">尚未添加时间点锚点；可直接在下方选 Mod 并点击「＋ 添加锚点」。</p>';
      return;
    }
    listEl.innerHTML = markers
      .map((m, idx) => {
        const title = modBySlug[m.mod_slug]?.title || m.title || m.mod_slug;
        const note = m.label && m.label !== title ? ` · ${escapeFn(m.label)}` : '';
        return `<div class="me-item"><span class="me-time">${fmtSec(m.second)}</span><strong class="me-mod">${escapeFn(title)}</strong><span class="me-note">${note}</span><button type="button" class="small ghost me-del" data-me-del="${idx}" aria-label="移除该锚点">移除</button></div>`;
      })
      .join('');
    listEl.querySelectorAll('[data-me-del]').forEach((b) => {
      b.onclick = () => {
        markers.splice(Number(b.dataset.meDel), 1);
        renderList();
      };
    });
  };

  container.querySelector('#marker-grab').onclick = () => {
    const v = getVideoEl ? getVideoEl() : null;
    if (!v) {
      toast('请先在下方上传一段视频预览，或直接手动输入秒数');
      return;
    }
    secEl.value = String(Math.max(0, Math.floor(v.currentTime || 0)));
    toast(`已读取视频时间点：${fmtSec(secEl.value)}`);
  };

  container.querySelector('#marker-add').onclick = () => {
    if (markers.length >= 12) {
      toast('单条视频最多添加 12 个玩法锚点');
      return;
    }
    const slug = (modEl.value || '').trim();
    if (!slug) {
      toast('请先选择一个要关联的 Mod');
      return;
    }
    const sec = Math.max(0, Math.min(86400, Math.floor(Number(secEl.value) || 0)));
    const label = (labelEl.value || '').trim().slice(0, 40);
    const exists = markers.some((m) => m.second === sec && m.mod_slug === slug);
    if (exists) {
      toast('同一秒数下已标记过这个 Mod');
      return;
    }
    markers.push({
      second: sec,
      mod_slug: slug,
      label,
      title: modBySlug[slug]?.title || slug,
    });
    labelEl.value = '';
    renderList();
  };

  renderList();
  return {
    getMarkers: () => markers.map((m) => ({
      second: m.second,
      mod_slug: m.mod_slug,
      label: m.label || '',
    })),
  };
}
