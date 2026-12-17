// Keep the selection inside the article where the drag started. Edge exposes
// caretPositionFromPoint, older WebViews use the equivalent Range API.
function caret(area, x, y) {
  const rect = area.getBoundingClientRect();
  const left = Math.max(rect.left + 1, Math.min(x, rect.right - 1));
  const top = Math.max(rect.top + 1, Math.min(y, rect.bottom - 1));
  const point = document.caretPositionFromPoint?.(left, top);
  const range = point ? null : document.caretRangeFromPoint?.(left, top);
  const node = point?.offsetNode || range?.startContainer;
  return node && area.contains(node) ? [node, point?.offset ?? range.startOffset] : null;
}

export function startTextDrag(area, event) {
  const { clientX: x, clientY: y } = event;
  const anchor = caret(area, x, y);
  const selection = getSelection();
  selection.removeAllRanges();
  let frame = 0;
  let moved = false;

  function move(e, scroll = true) {
    cancelAnimationFrame(frame);
    if (!moved && Math.hypot(e.clientX - x, e.clientY - y) < 4) return;
    moved = true;
    if (!anchor || !area.isConnected) return;
    const end = caret(area, e.clientX, e.clientY);
    if (end) selection.setBaseAndExtent(...anchor, ...end);
    if (!scroll) return;
    const dy = e.clientY < 86 ? -12 : e.clientY > innerHeight - 40 ? 12 : 0;
    if (dy) {
      const before = window.scrollY;
      window.scrollBy({top: dy, behavior: 'instant'});
      if (before !== window.scrollY) frame = requestAnimationFrame(() => move(e));
    }
  }

  return {
    move,
    finish(e) {
      move(e, false);
      // null means a tap. Empty text after dragging is never a full-page pick.
      return moved ? selection.toString().trim() : null;
    },
    clear() {
      cancelAnimationFrame(frame);
      selection.removeAllRanges();
    },
  };
}
