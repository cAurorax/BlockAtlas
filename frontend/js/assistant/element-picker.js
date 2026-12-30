// Read rendered text nodes, never HTML, field values, links or data attributes.
// Check descendants too: a selected panel can contain a protected form.
const excluded = [
  '#assistant-root', '[data-private]', '#personal-model-dialog', '#admin-models', '.model-form',
  'input', 'textarea', 'select', '[contenteditable]', '[name=key]', '[name=token]', '#lv-log-wrap',
  '[hidden]', '[inert]', '[aria-hidden=true]', 'script', 'style', 'template', 'iframe', 'object', 'embed',
].join(',');
const control = 'button,a[href],[role=button],[role=tab],[role=link],summary';
export const keyboardElements = control + ',h1,h2,h3,h4,h5,h6,p,li,td,th,label,dt,dd,[aria-label]';

export function canQuote(el) {
  return !el.closest(excluded) && el.getClientRects().length &&
    (!el.checkVisibility || el.checkVisibility({opacityProperty:true, visibilityProperty:true}));
}

export function elementContent(el) {
  const parts = [], media = [];
  let length = 0, words = 0;
  function append(text) {
    if (!text) return;
    length += text.length;
    if (text.trim()) words++;
    parts.push(text);
  }
  function visit(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      append(node.data.replace(/[ \t\r\n]+/g, ' '));
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches(excluded)) return;
    const style = getComputedStyle(node);
    if (style.display === 'none' || style.visibility !== 'visible' || style.opacity === '0' ||
        style.contentVisibility === 'hidden') return;
    if (node.matches('br')) return append('\n');
    // Read the pixels, not the alt text or filename, for actual media.
    // Keep small decorative icons out of otherwise textual references.
    if (node.matches('img,video,canvas,svg') || style.backgroundImage.includes('url(')) {
      const rect = node.getBoundingClientRect();
      const inView=rect.bottom>0 && rect.right>0 && rect.left<innerWidth && rect.top<innerHeight;
      if (rect.width && rect.height && (inView || node.matches('img,canvas'))) {
        media.push({node, size:Math.max(rect.width,rect.height)});
      }
      if (node.matches('img,video,canvas,svg')) return;
    }
    const block = !style.display.startsWith('inline') && style.display !== 'contents';
    if (block) append('\n');
    const start = words, previousMedia = media.length;
    for (const child of node.childNodes) {
      if (length > 12000) throw Error('内容过长，请按 ↓ 缩小选区。');
      visit(child);
    }
    // Icon-only controls have no rendered text. Use their accessible name.
    if (words === start && previousMedia === media.length) {
      append(node.getAttribute('aria-label') || node.getAttribute('alt') || node.getAttribute('title'));
    }
    if (block) append('\n');
    else if (node.matches(control)) append(' ');
  }
  visit(el);
  const text = parts.join('').split('\n').map(line => line.trim().replace(/\s+/g,' ')).filter(Boolean).join('\n');
  return {text, media:media.filter(item=>!text || item.size>=32).map(item=>item.node)};
}

// Prefer a whole control to a glyph inside it. Stay within the current view.
export function textTarget(node, host) {
  if (!host.contains(node) || node.closest('#assistant-root,[data-private],input,textarea,select,[contenteditable]')) return null;
  const el = node.closest(control) || node.closest('[aria-hidden=true]')?.parentElement || node.closest('svg') || node;
  return el && host.contains(el) && el !== host && !el.matches('main,#content') && canQuote(el) ? el : null;
}

export function createSpotlight(bar, signal) {
  const box = document.createElement('div');
  box.className = 'orb-spotlight';
  box.setAttribute('aria-hidden','true');
  bar.before(box);
  let current, region;
  function place() {
    const rect = region || current?.getBoundingClientRect();
    box.hidden = !rect?.width || !rect.height;
    if (box.hidden) return;
    Object.assign(box.style, {
      left:rect.left+'px', top:rect.top+'px', width:rect.width+'px', height:rect.height+'px',
    });
  }
  const observer = new ResizeObserver(place);
  window.addEventListener('scroll', place, {capture:true, signal});
  window.addEventListener('resize', place, {signal});
  signal.addEventListener('abort', () => {
    observer.disconnect();
    current?.classList.remove('orb-highlight');
    box.remove();
  });
  box.hidden = true;
  return (el, rect) => {
    observer.disconnect();
    current?.classList.remove('orb-highlight');
    current = el;
    region = rect;
    current?.classList.add('orb-highlight');
    if (current) observer.observe(current);
    place();
  };
}
