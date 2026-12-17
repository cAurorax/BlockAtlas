import { resourceImage } from './resource-images.js';

export function createResourceActions({ api, esc }) {
  function asset(path) {
    const supported = path?.startsWith('/static/images/') || path?.startsWith('https://cdn.modrinth.com/');
    return supported || path?.startsWith('/api/resource-cache/image?') ? esc(resourceImage(path)) : '';
  }

  function fmtDownloads(n) {
    const v = Number(n || 0);
    if (v >= 1e8) return (v / 1e8).toFixed(1) + ' 亿次下载';
    if (v >= 1e4) return (v / 1e4).toFixed(1) + ' 万次下载';
    return v + ' 次下载';
  }

  function removeShader(shaders, key) {
    return api('/pack/shaders', {
      method: 'POST',
      body: { expected_slugs: shaders, slugs: shaders.filter((k) => k !== key) },
    });
  }

  return { asset, fmtDownloads, removeShader };
}
