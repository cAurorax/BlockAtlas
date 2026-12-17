export const pageSize = 12;

// Both resource APIs use the same one-based page numbers in the UI.
export function resourcePager(root, kind, grid, load) {
  const name = kind === 'mod' ? 'Mod' : '光影包';
  root.innerHTML = `<div class="page-steps">
    <button type="button" class="small ghost" id="${kind}-prev" disabled>上一页</button>
    <span id="${kind}-page" role="status"></span>
    <button type="button" class="small ghost" id="${kind}-next" disabled>下一页</button>
  </div>
  <form class="page-jump" hidden novalidate>
    <input id="${kind}-page-input" type="text" inputmode="numeric" autocomplete="off"
      aria-label="${name} 目标页码" aria-describedby="${kind}-page" placeholder="页码">
    <button type="submit" class="small" id="${kind}-jump">跳转</button>
  </form>`;
  const [prev, next, jump] = root.querySelectorAll('button');
  const label = root.querySelector('[role=status]'),
    form = root.querySelector('form'),
    input = form.querySelector('input');
  let current = 1,
    last = 1;
  function loading() {
    prev.disabled = next.disabled = input.disabled = jump.disabled = true;
    root.setAttribute('aria-busy', 'true');
  }
  function update(page, total) {
    current = page;
    last = Math.max(1, Math.ceil(total / pageSize));
    label.textContent = total === null ? '离线资源' : `第 ${current} 页 · 共 ${last} 页`;
    prev.disabled = total === null || current <= 1;
    next.disabled = current >= last;
    form.hidden = last <= 1;
    input.value = '';
    input.setCustomValidity('');
    input.disabled = jump.disabled = false;
    root.removeAttribute('aria-busy');
  }
  async function go(page) {
    if (page === current || input.disabled) return;
    await load(page);
    if (page !== current || !grid.getClientRects().length) return;
    if (grid.getBoundingClientRect().top < 0) grid.scrollIntoView({ block: 'start' });
  }
  prev.onclick = () => go(current - 1);
  next.onclick = () => go(current + 1);
  input.oninput = () => input.setCustomValidity('');
  form.onsubmit = (e) => {
    e.preventDefault();
    const value = input.value.trim(),
      page = Number(value);
    if (!/^\d+$/.test(value) || page < 1 || page > last) {
      input.setCustomValidity(`请输入 1 至 ${last} 之间的整数页码`);
      input.reportValidity();
      input.select();
      return;
    }
    input.value = '';
    go(page);
  };
  return { loading, update };
}
