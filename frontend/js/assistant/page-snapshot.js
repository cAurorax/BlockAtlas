// Rasterize the player viewport locally. Only the resulting pixels enter the
// normal image attachment flow. Never request browser or desktop capture.
const visible = node => {
  const r = node.getBoundingClientRect();
  return r.width && r.height && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight;
};

function pixels(source, width, height) {
  const canvas = document.createElement('canvas');
  const scale = Math.min(1, 1600 / Math.max(width, height));
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  canvas.getContext('2d').drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas;
}

function styles(sheet) {
  try {
    return Array.from(sheet.cssRules, rule =>
      rule instanceof CSSImportRule ? styles(rule.styleSheet) : rule.cssText
    ).join('\n');
  } catch {
    return ''; // A cross-origin stylesheet may not expose its rules.
  }
}

function inlineMedia(node, copy) {
  const width = node.naturalWidth || node.videoWidth || node.width;
  const height = node.naturalHeight || node.videoHeight || node.height;
  copy.removeAttribute('srcset');
  copy.removeAttribute('src');
  copy.removeAttribute('poster');
  // Preserve layout above the fold when a scrolled image has intrinsic dimensions.
  if (node.offsetWidth && node.offsetHeight) {
    copy.style.width = node.offsetWidth + 'px';
    copy.style.height = node.offsetHeight + 'px';
  }
  if (!visible(node) || !width || !height) return;
  try {
    const data = pixels(node, width, height).toDataURL();
    if (node instanceof HTMLImageElement) {
      copy.loading = 'eager';
      copy.src = data;
    } else if (node instanceof HTMLVideoElement) {
      copy.poster = data;
    } else {
      copy.style.backgroundImage = 'url(' + data + ')';
      copy.style.backgroundSize = '100% 100%';
    }
  } catch {
    // Leave protected media blank without bypassing the browser's origin checks.
  }
}

export async function pageSnapshot(focus = null) {
  const app = document.querySelector('#app');
  if (focus && !app.contains(focus)) throw Error('请在玩家页面选取图片。');
  const width = document.documentElement.clientWidth, height = innerHeight;
  const inert = document.implementation.createHTMLDocument('');
  const html = inert.importNode(document.documentElement, false);
  const body = inert.importNode(document.body, false);
  const copy = inert.importNode(app, true);
  const style = inert.createElement('style');
  html.append(style, body);
  body.append(copy);
  // Move page content while keeping fixed navigation anchored to the viewport.
  copy.style.position = 'relative';
  copy.style.top = -scrollY + 'px';
  copy.style.left = -scrollX + 'px';
  const originals = app.querySelectorAll('*');
  const backgrounds = new Map();
  copy.querySelectorAll('*').forEach((clone, i) => {
    const node = originals[i];
    // Preserve layout, but exclude unrelated layers (e.g. a floating header
    // obscuring the card) and protected subtrees from element snapshots.
    if (focus && ((!focus.contains(node) && !node.contains(focus)) ||
        node.matches('[data-private],input,textarea,select,[contenteditable],.model-form,#lv-log-wrap,[inert]'))) {
      clone.style.setProperty('opacity','0','important');
      return;
    }
    if (node.matches('img,video,canvas')) inlineMedia(node, clone);
    if (node.matches('input,textarea,[contenteditable]')) {
      if (node.matches('input,textarea')) clone.value = '';
      clone.removeAttribute('value');
      clone.textContent = '';
      if (node.matches('input[type=password],input[name=key]')) clone.style.visibility = 'hidden';
    }
    if (node.matches('option')) clone.toggleAttribute('selected', node.selected);
    if (node.scrollTop || node.scrollLeft) {
      for (const child of clone.children) child.style.translate = -node.scrollLeft + 'px ' + -node.scrollTop + 'px';
    }
    if (visible(node)) {
      for (const pseudo of [null, '::before', '::after']) {
        const bg = getComputedStyle(node, pseudo).backgroundImage;
        for (const [, src] of bg.matchAll(/url\("([^"]+)"\)/g)) {
          if (src.startsWith(location.origin + '/static/')) backgrounds.set(src, null);
        }
      }
    }
  });
  copy.querySelectorAll('script,iframe,object,embed,source,#assistant-root,dialog').forEach(node => node.remove());
  if (!focus) copy.querySelectorAll('[data-private]').forEach(node => node.remove());
  // SVG image documents cannot load external images. Embed local artwork only.
  await Promise.all([...backgrounds.keys()].map(async src => {
    const img = new Image();
    img.src = src;
    try {
      await img.decode();
      const canvas = pixels(img, img.naturalWidth, img.naturalHeight);
      backgrounds.set(src, canvas.width > 900 ? canvas.toDataURL('image/jpeg', .88) : canvas.toDataURL());
    } catch { /* Keep the normal background color if artwork is unavailable. */ }
  }));
  const embed = text => text.replace(/url\(["']?((?:https?:\/\/[^/]+)?\/static\/[^'")]+)["']?\)/g,
    (_, src) => 'url("' + (backgrounds.get(new URL(src, location.origin).href) || '') + '")');
  for (const el of copy.querySelectorAll('[style*="url("]')) el.setAttribute('style', embed(el.getAttribute('style')));
  const css = embed(Array.from(document.styleSheets, styles).join('\n').replaceAll(':root', 'html'));
  style.textContent = css + '\n*{animation:none!important;transition:none!important}' +
    '\nbody.orb-picking #content .journal-card h3.post-text{outline:none}';
  const markup = new XMLSerializer().serializeToString(html);
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + width + '" height="' + height +
    '"><foreignObject width="100%" height="100%">' + markup + '</foreignObject></svg>';
  const image = new Image();
  image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  await image.decode();
  return pixels(image, width, height);
}
