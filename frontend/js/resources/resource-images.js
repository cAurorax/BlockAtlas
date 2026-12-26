// Only CDN images go through the bounded local cache. Bundled textures are already on disk.
export function resourceImage(url, kind = 'icon') {
  if (!url?.startsWith('https://cdn.modrinth.com/')) return url;
  return '/api/resource-cache/image?' + new URLSearchParams({ kind, url });
}

export function installResourceImageFallback(root = document) {
  root.addEventListener(
    'error',
    (e) => {
      const img = e.target;
      if (!(img instanceof HTMLImageElement) || img.dataset.fallback) return;
      if (!img.matches('.resource > img, .mp-hero > img')) return;
      img.dataset.fallback = '1';
      const isShader = Boolean(img.closest('[data-kind="shader"]'));
      img.src = isShader
        ? '/static/vanilla/item/amethyst_shard.png'
        : '/static/vanilla/item/diamond_pickaxe.png';
    },
    true,
  );
}

// Sanitizing a decorative badge can leave a paragraph of empty links and
// line breaks. Drop empty wrappers without touching intentional text breaks.
function trimEmptyBlocks(parent) {
  for (const node of [...parent.querySelectorAll('a,span,strong,em,p,div,h1,h2,h3,h4,h5,h6')].reverse()) {
    if (node.closest('pre,code')) continue;
    if (!node.textContent.trim() && !node.querySelector('img,hr,table,details')) {
      node.remove();
    }
  }
  const block = 'p,div,ul,ol,h1,h2,h3,h4,h5,h6,table,hr,blockquote,pre,details';
  function bordersBlock(node, direction) {
    let sibling = node[direction];
    while (sibling?.nodeType === Node.TEXT_NODE && !sibling.textContent.trim()) sibling = sibling[direction];
    return !sibling || sibling.matches?.(block);
  }
  for (const br of parent.querySelectorAll('br')) {
    if (br.closest('pre,code')) continue;
    if (bordersBlock(br, 'previousSibling') || bordersBlock(br, 'nextSibling')) br.remove();
  }
}

export function showDescription(container, sanitizedHtml) {
  // Resolve sources before insertion so the browser never starts a second CDN request.
  const template = document.createElement('template');
  template.innerHTML = sanitizedHtml;
  const content = template.content;
  for (const image of content.querySelectorAll('img')) {
    if (!image.getAttribute('src')) {
      image.remove();
      continue;
    }
    image.onerror = () => {
      image.remove();
      trimEmptyBlocks(container);
    };
    image.loading = 'lazy';
    image.decoding = 'async';
    image.src = resourceImage(image.getAttribute('src'), 'preview');
  }
  trimEmptyBlocks(content);
  for (const table of content.querySelectorAll('table')) {
    const wrap = document.createElement('div');
    wrap.className = 'mp-table';
    table.replaceWith(wrap);
    wrap.append(table);
  }
  container.replaceChildren(content);
}
