import { mountViewport } from './viewport.js';

function controls(multiple) {
  const navigation = multiple ? `<div class="lightbox-nav">
    <button type="button" class="small ghost" id="lb-prev" aria-label="上一张">‹ 上一张</button>
    <span id="lb-idx" aria-live="polite"></span>
    <button type="button" class="small ghost" id="lb-next" aria-label="下一张">下一张 ›</button>
  </div>` : '';
  return `<div class="lightbox-bar">${navigation}
    <div class="lightbox-zoom">
      <button type="button" class="small ghost" id="lb-out" aria-label="缩小">−</button>
      <span id="lb-scale">100%</span>
      <button type="button" class="small ghost" id="lb-in" aria-label="放大">＋</button>
      <button type="button" class="small ghost" id="lb-reset">重置</button>
    </div>
  </div>
  <div class="lightbox-stage" id="lb-stage" tabindex="0" aria-label="照片预览，放大后可拖动或使用方向键平移">
    <img class="photo-full" id="lb-img" draggable="false" alt="照片预览">
  </div>`;
}

// Each caller supplies a snapshot of the album in display order.
// The host owns the dialog and focus. The viewer owns its content until close.
export function createPhotoPreview(openModal) {
  let active;
  return function openPhotos(photos, startIndex = 0) {
    if (!photos[startIndex]) return;
    active?.abort();
    const session = new AbortController();
    const { signal } = session;
    active = session;
    const { modal, heading } = openModal(photos[startIndex].filename || '照片预览', controls(photos.length > 1));
    const find = selector => modal.querySelector(selector);
    const stage = find('#lb-stage');
    const image = find('#lb-img');
    const label = find('#lb-scale');
    const counter = find('#lb-idx');
    const viewport = mountViewport(stage, scale => {
      label.textContent = Math.round(scale * 100) + '%';
    }, signal);
    let index = startIndex;

    function show(next) {
      index = (next + photos.length) % photos.length;
      const {url, filename} = photos[index];
      image.alt = filename || '照片预览';
      heading.textContent = image.alt;
      image.src = url;
      if (counter) counter.textContent = `${index + 1} / ${photos.length}`;
      viewport.reset();
    }

    function onClick(selector, handler) {
      find(selector).addEventListener('click', handler, { signal });
    }
    onClick('#lb-out', () => viewport.zoomBy(-0.25));
    onClick('#lb-in', () => viewport.zoomBy(0.25));
    onClick('#lb-reset', viewport.reset);
    if (counter) {
      onClick('#lb-prev', () => show(index - 1));
      onClick('#lb-next', () => show(index + 1));
    }

    function onKey(e) {
      if (!stage.isConnected || e.ctrlKey || e.metaKey || e.altKey) return;
      const switchPhoto = counter && (e.target !== stage || !viewport.canPanX);
      if (e.key === '+' || e.key === '=') viewport.zoomBy(0.25);
      else if (e.key === '-') viewport.zoomBy(-0.25);
      else if (e.key === '0') viewport.reset();
      else if (switchPhoto && e.key === 'ArrowLeft') show(index - 1);
      else if (switchPhoto && e.key === 'ArrowRight') show(index + 1);
      else if (e.key === 'ArrowLeft') viewport.panBy(64, 0);
      else if (e.key === 'ArrowRight') viewport.panBy(-64, 0);
      else if (e.key === 'ArrowUp') viewport.panBy(0, 64);
      else if (e.key === 'ArrowDown') viewport.panBy(0, -64);
      else return;
      e.preventDefault();
    }

    modal.addEventListener('keydown', onKey, { signal });
    modal.addEventListener('close', () => {
      // A close event can be delivered after the same dialog has reopened.
      if (!modal.open) session.abort();
    }, { signal });
    show(startIndex);
  };
}
