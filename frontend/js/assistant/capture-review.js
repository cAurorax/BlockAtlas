import {canvasImage, encodeUpload} from './assistant-image.js';

const full = [0, 0, 1, 1];
const clamp = (n, low=0, high=1) => Math.min(high, Math.max(low, n));
const edges = ['nw','n','ne','e','se','s','sw','w'];

// The frozen canvas and selection overlay are separate. Only read from the
// original canvas on confirmation, never from a re-rendered page or preview.
export function reviewCapture(canvas, {region, pageShot, signal}) {
  if (signal.aborted) return null;
  const dialog = document.createElement('dialog');
  dialog.className = 'orb-crop' + (pageShot ? ' orb-page-shot' : '');
  dialog.setAttribute('aria-label', '调整截图选区');
  dialog.innerHTML = `
    <div class="orb-image">
      <div class="orb-region">${edges.map(edge => `<i data-grip="${edge}"></i>`).join('')}</div>
    </div>
    <div class="orb-crop-foot">
      <small role="status"></small>
      <button type="button" data-full title="恢复完整画面" aria-label="恢复完整画面">
        <svg viewBox="0 0 24 24"><path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/></svg>
      </button>
      <button type="button" data-cancel title="取消 (Esc)" aria-label="取消截图">
        <svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
      <button type="button" data-ok title="确认 (Enter)" aria-label="确认截图" autofocus>
        <svg viewBox="0 0 24 24"><path d="m4 12 5 5L20 6"/></svg>
      </button>
    </div>`;
  const stage = dialog.querySelector('.orb-image');
  const mark = dialog.querySelector('.orb-region');
  const bar = dialog.querySelector('.orb-crop-foot');
  const note = bar.querySelector('small');
  const ok = bar.querySelector('[data-ok]');
  stage.prepend(canvas);
  let box = region || full, drag, result = null;
  const isFull = () => box.every((v,i) => v === full[i]);
  const pixels = () => [
    Math.round((box[2]-box[0])*canvas.width),
    Math.round((box[3]-box[1])*canvas.height),
  ];

  function draw() {
    const [l,t,r,b] = box;
    Object.assign(mark.style, {
      left:l*100+'%', top:t*100+'%', width:(r-l)*100+'%', height:(b-t)*100+'%',
      cursor:isFull() ? 'crosshair' : 'move',
    });
    const [w,h] = pixels();
    note.textContent = w+' × '+h;
    ok.disabled = Math.min(w,h)<6;
    // Align the toolbar with the lower right corner. Prefer outside the
    // selection, then move inside for a viewport-sized capture.
    const rect = mark.getBoundingClientRect();
    const width = bar.offsetWidth, height = bar.offsetHeight;
    const below = rect.bottom+12, above = rect.top-12-height;
    const y = below+height+8 <= innerHeight ? below : above>=8 ? above : rect.bottom-height-16;
    bar.style.left = clamp(rect.right-width,8,innerWidth-width-8)+'px';
    bar.style.top = clamp(y,8,innerHeight-height-8)+'px';
  }
  function point(e) {
    const rect = stage.getBoundingClientRect();
    return [clamp((e.clientX-rect.left)/rect.width),clamp((e.clientY-rect.top)/rect.height)];
  }
  stage.onpointerdown = e => {
    if (e.button!==0 || drag || !e.isPrimary) return;
    e.preventDefault();
    const mode = e.target.dataset.grip || (mark.contains(e.target) && !isFull() ? 'move' : 'new');
    drag = {id:e.pointerId, mode, start:point(e), box};
    stage.setPointerCapture(e.pointerId);
    bar.style.visibility = 'hidden';
  };
  stage.onpointermove = e => {
    if (drag?.id!==e.pointerId) return;
    const {mode, start:[x,y], box:[l,t,r,b]} = drag;
    const [u,v] = point(e);
    if (mode==='new') {
      box = [Math.min(x,u),Math.min(y,v),Math.max(x,u),Math.max(y,v)];
    } else if (mode==='move') {
      const dx = clamp(u-x,-l,1-r), dy = clamp(v-y,-t,1-b);
      box = [l+dx,t+dy,r+dx,b+dy];
    } else {
      const dx = 6/canvas.width, dy = 6/canvas.height;
      box = [
        mode.includes('w') ? clamp(l+u-x,0,r-dx) : l,
        mode.includes('n') ? clamp(t+v-y,0,b-dy) : t,
        mode.includes('e') ? clamp(r+u-x,l+dx,1) : r,
        mode.includes('s') ? clamp(b+v-y,t+dy,1) : b,
      ];
    }
    draw();
  };
  stage.onpointerup = stage.onpointercancel = e => {
    if (drag?.id!==e.pointerId) return;
    if (e.type==='pointercancel' || Math.min(...pixels())<6) box = drag.box;
    drag = null;
    bar.style.visibility = '';
    draw();
    // Hiding the toolbar during a drag moves focus to the document in Edge.
    ok.focus({preventScroll:true});
  };
  const cancel = () => dialog.close();
  bar.querySelector('[data-cancel]').onclick = cancel;
  bar.querySelector('[data-full]').onclick = () => {box=full; draw(); ok.focus()};
  ok.onclick = () => {
    if (drag) return;
    try {
      const cropped = !isFull();
      const image = cropped ? canvasImage(canvas,canvas.width,canvas.height,box) : canvas;
      result = {...encodeUpload(image),cropped,box};
      dialog.close();
    } catch (err) {
      note.textContent = err.message;
    }
  };
  dialog.onkeydown = e => {
    e.stopPropagation();
    if (e.key==='Enter' && e.target===dialog) ok.click();
  };
  dialog.oncontextmenu = e => e.preventDefault();
  dialog.onwheel = e => e.preventDefault();
  document.body.append(dialog);
  dialog.showModal();
  const observer = new ResizeObserver(draw);
  observer.observe(dialog);
  observer.observe(stage);
  signal.addEventListener('abort',cancel,{once:true});
  draw();
  return new Promise(resolve => {
    dialog.onclose = () => {
      signal.removeEventListener('abort',cancel);
      observer.disconnect();
      dialog.remove();
      resolve(result);
    };
  });
}
