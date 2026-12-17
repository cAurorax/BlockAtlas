const clamp = (value, min, max) => Math.max(min, Math.min(value, max));

// A viewport owns only the transform and gestures of the image inside its stage.
export function mountViewport(stage, onScale, signal) {
  const image = stage.querySelector('img');
  const pointers = new Map();
  let scale = 1, x = 0, y = 0;
  let limitX = 0, limitY = 0;

  // Offsets are measured from the centre of the viewport in screen pixels.
  // Each oversized axis can reach either edge. Smaller axes stay centred.
  function move(left, top) {
    x = clamp(left, -limitX, limitX);
    y = clamp(top, -limitY, limitY);
    image.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
  }

  function zoom(next, anchorX = 0, anchorY = 0, dx = 0, dy = 0) {
    next = clamp(next, 0.5, 3.5);
    const ratio = next / scale;
    const frame = stage.getBoundingClientRect();
    const photo = image.getBoundingClientRect();
    limitX = Math.max(0, (photo.width * ratio - frame.width) / 2);
    limitY = Math.max(0, (photo.height * ratio - frame.height) / 2);
    scale = next;
    // Keep the same point under the wheel or between the two fingertips.
    move(anchorX + (x - anchorX) * ratio + dx, anchorY + (y - anchorY) * ratio + dy);
    onScale(scale);
    stage.classList.toggle('can-pan', limitX > 0 || limitY > 0);
  }

  function reset() {
    pointers.clear();
    stage.classList.remove('dragging');
    x = y = 0;
    zoom(1);
  }

  function point(e) {
    const box = stage.getBoundingClientRect();
    return {x: e.clientX - box.left - box.width / 2, y: e.clientY - box.top - box.height / 2};
  }

  stage.addEventListener('pointerdown', e => {
    if (e.button !== 0 || pointers.size >= 2) return;
    stage.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, point(e));
    stage.classList.add('dragging');
  }, { signal });
  stage.addEventListener('pointermove', e => {
    const previous = pointers.get(e.pointerId);
    if (!previous) return;
    const current = point(e);
    const dx = current.x - previous.x, dy = current.y - previous.y;
    if (pointers.size === 1) {
      move(x + dx, y + dy);
    } else {
      const other = [...pointers.values()].find(p => p !== previous);
      const distance = p => Math.max(1, Math.hypot(p.x - other.x, p.y - other.y));
      zoom(scale * distance(current) / distance(previous),
        (previous.x + other.x) / 2, (previous.y + other.y) / 2, dx / 2, dy / 2);
    }
    pointers.set(e.pointerId, current);
  }, { signal });
  function releasePointer(e) {
    pointers.delete(e.pointerId);
    if (!pointers.size) stage.classList.remove('dragging');
  }
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    stage.addEventListener(type, releasePointer, { signal });
  }
  stage.addEventListener('wheel', e => {
    if (!e.deltaY) return;
    e.preventDefault();
    const anchor = point(e);
    zoom(scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15), anchor.x, anchor.y);
  }, { passive: false, signal });
  stage.addEventListener('dblclick', e => {
    const anchor = point(e);
    if (scale > 1.05) reset();
    else zoom(2, anchor.x, anchor.y);
  }, { signal });

  function fitPhoto() {
    stage.classList.toggle('landscape', image.naturalWidth > image.naturalHeight);
    zoom(scale);
  }
  image.addEventListener('load', fitPhoto, { signal });
  const resize = new ResizeObserver(() => zoom(scale));
  resize.observe(stage);
  resize.observe(image);
  signal.addEventListener('abort', () => {
    resize.disconnect();
    pointers.clear();
  }, { once: true });

  return {
    reset,
    zoomBy: step => zoom(scale + step),
    panBy: (dx, dy) => move(x + dx, y + dy),
    get canPanX() { return limitX > 0; },
  };
}
