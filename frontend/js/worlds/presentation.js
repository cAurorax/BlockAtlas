const date = ms => ms ? new Date(ms).toLocaleString('zh-CN', {hour12:false}) : '未知';
function bytes(size) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  let i = 0;
  while (size >= 1024 && i < units.length - 1) { size /= 1024; i++; }
  return `${Number(size.toFixed(1))} ${units[i]}`;
}

export function worldPresentation(esc) {
  const button = (action, text, style = '') =>
    `<button type="button" class="wa-btn ${style}" data-action="${action}">${text}</button>`;
  const link = (url, text, name) =>
    `<a class="wa-btn" href="${esc(url)}" download="${esc(name)}">${text}</a>`;
  const empty = text => `<p class="wa-empty">${esc(text)}</p>`;
  return { button, link, empty, bytes, date };
}
