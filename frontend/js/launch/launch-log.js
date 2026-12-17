import {api, modal, openModal} from '../app/player-client.js';

const MAX_ROWS = 2000;
const MAX_PICK = 80;

function logRow(text, number) {
  const row = document.createElement('div');
  row.className = 'lv-log-row';
  row.dataset.line = String(number);
  if (/\b(ERROR|FATAL)\b|Exception:|Error:/.test(text)) row.dataset.level = 'error';
  else if (/\bWARN\b/.test(text)) row.dataset.level = 'warn';
  row.textContent = text;
  return row;
}

// Keep the modal content separate from the launch page's status updates.
export function createLogViewer() {
  let view = null;
  let pending = null;
  let offset = -1;
  let next = 1;

  function close() {
    if (view?.isConnected && modal.open) modal.close();
    pending?.abort();
    pending = null;
    view = null;
  }

  function open() {
    if (view?.isConnected && modal.open) return;
    openModal('运行日志', `<section id="lv-log-wrap">
      <div class="lv-log-bar">
        <strong id="lv-log-source">正在读取日志…</strong>
        <button class="ghost small" id="lv-log-refresh">刷新</button>
      </div>
      <div id="lv-log-text" aria-label="运行日志内容" tabindex="0"></div>
      <div class="lv-log-bar" id="lv-log-info">
        <small id="lv-log-count" role="status"></small>
        <button class="ghost small" id="lv-log-tail">回到最新</button>
      </div>
      <div class="lv-log-bar" id="lv-log-pick" hidden>
        <small aria-live="polite">点选或拖选日志行</small>
        <button class="ghost small" data-cancel>取消</button>
        <button class="small" data-confirm disabled>引用所选</button>
      </div>
    </section>`, 'console');
    const current = view = modal.querySelector('#lv-log-wrap');
    offset = -1;
    next = 1;
    const list = view.querySelector('#lv-log-text');
    view.querySelector('#lv-log-refresh').onclick = () => refresh(true);
    view.querySelector('#lv-log-tail').onclick = () => { list.scrollTop = list.scrollHeight; };
    modal.addEventListener('close', () => {
      if (view === current) close();
      current.remove();
    }, {once:true});
    current.addEventListener('log-resume', () => refresh());
    refresh();
  }

  async function refresh(reset = false) {
    if (!view?.isConnected || !modal.open || view.hasAttribute('data-picking')) return;
    if (reset) pending?.abort();
    else if (pending) return;
    const request = pending = new AbortController();
    const list = view.querySelector('#lv-log-text');
    const count = view.querySelector('#lv-log-count');
    const title = view.querySelector('#lv-log-source');
    try {
      const suffix = reset || offset < 0 ? '?lines=500' : `?offset=${offset}`;
      const data = await api('/launch/logs' + suffix, {signal:request.signal});
      if (pending !== request || !list.isConnected || view.hasAttribute('data-picking')) return;
      const name = data.path?.split(/[\\/]/).pop() || '';
      if (!data.reset && name !== view.dataset.source) return refresh(true);
      const updateCount = () => {
        const first = list.firstElementChild?.dataset.line;
        const label = first ? `第 ${first}–${next - 1} 行${data.running ? ' · 运行中' : ''}`
          : '尚无日志内容';
        if (count.textContent !== label) count.textContent = label;
      };
      if (!data.reset && !data.text) return updateCount();
      const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 36;
      const text = data.text.replace(/\r\n/g,'\n');
      const lines = text || data.line_count ? text.split('\n') : [];
      if (data.reset) {
        list.replaceChildren();
        view.dataset.source = name;
        title.textContent = name || '暂无运行日志';
        title.title = name;
        next = data.first_line || 1;
      } else if (text.endsWith('\n')) lines.pop();
      offset = data.offset;
      const fragment = document.createDocumentFragment();
      if (lines.length > MAX_ROWS) next += lines.length - MAX_ROWS;
      for (const line of lines.slice(-MAX_ROWS)) fragment.append(logRow(line, next++));
      list.append(fragment);
      while (list.childElementCount > MAX_ROWS) list.firstElementChild.remove();
      updateCount();
      if (atEnd || data.reset) list.scrollTop = list.scrollHeight;
    } catch (error) {
      if (!request.signal.aborted) {
        if (!list.childElementCount) title.textContent = '无法读取日志';
        count.textContent = error.message;
      }
    } finally {
      if (pending === request) pending = null;
    }
  }

  return {open, close, refresh};
}

// Selection is a local interaction. Send only line numbers and a digest to the
// launcher, which verifies the current file and creates a scoped attachment.
export async function logReference(view, rows, signal) {
  if (rows.length > MAX_PICK) throw Error(`一次最多选择 ${MAX_PICK} 行`);
  const text = rows.map(row => row.textContent).join('\n');
  if (!text.trim()) throw Error('请选择有内容的行');
  const bytes = new TextEncoder().encode(text);
  if (bytes.length > 12288) throw Error('已超过 12 KB，请减少行数');
  const source = view.dataset.source;
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  const digest = [...new Uint8Array(hash)].map(n => n.toString(16).padStart(2,'0')).join('');
  const numbers = rows.map(row => Number(row.dataset.line));
  const result = await api('/launch/logs/selection', {
    method:'POST', body:{source, numbers, digest}, signal,
  });
  return {data:{kind:'log',token:result.token}, icon:'console', excerpt:true,
    label:'启动日志 · ' + result.name, lines:result.lines};
}

export function pickLogLines(view, {onSelect, onCancel, toast}) {
  const list = view.querySelector('#lv-log-text');
  const rows = [...list.children];
  if (!rows.length) {
    toast('暂无可选的日志行');
    onCancel();
    return () => {};
  }
  const bar = view.querySelector('#lv-log-pick');
  const info = view.querySelector('#lv-log-info');
  const confirm = bar.querySelector('[data-confirm]');
  const hint = bar.querySelector('small');
  const refresh = view.querySelector('#lv-log-refresh');
  const controller = new AbortController();
  const {signal} = controller;
  const selected = new Set();
  let anchor = null, drag = null, busy = false;
  view.setAttribute('data-picking', '');
  info.hidden = true;
  refresh.disabled = true;
  bar.hidden = false;

  function update() {
    hint.textContent = selected.size ? `已选 ${selected.size} 行` : '点击或拖选日志行，Shift 连选';
    confirm.disabled = busy || selected.size === 0;
  }
  function mark(row, checked) {
    if (checked) selected.add(row);
    else selected.delete(row);
    row.setAttribute('aria-selected', String(checked));
  }
  function range(start, end, before, add) {
    const a = rows.indexOf(start), b = rows.indexOf(end);
    const changed = rows.slice(Math.min(a,b), Math.max(a,b)+1);
    const result = new Set(before);
    for (const row of changed) add ? result.add(row) : result.delete(row);
    if (result.size > MAX_PICK) {
      hint.textContent = `一次最多选择 ${MAX_PICK} 行`;
      return;
    }
    for (const row of selected) if (!result.has(row)) mark(row, false);
    for (const row of result) if (!selected.has(row)) mark(row, true);
    update();
  }
  function finish() {
    controller.abort();
    view.removeAttribute('data-picking');
    view.dispatchEvent(new Event('log-resume'));
    bar.hidden = true;
    info.hidden = false;
    refresh.disabled = false;
    list.removeAttribute('role');
    list.removeAttribute('aria-multiselectable');
    for (const row of rows) {
      row.removeAttribute('role');
      row.removeAttribute('aria-selected');
      row.removeAttribute('tabindex');
    }
  }
  function cancel() {
    if (signal.aborted) return;
    finish();
    onCancel();
  }
  async function attach() {
    if (!selected.size || busy) return;
    busy = true;
    confirm.disabled = true;
    hint.textContent = '正在准备日志…';
    try {
      const reference = await logReference(view, rows.filter(row => selected.has(row)), signal);
      if (signal.aborted) return;
      finish();
      onSelect(reference);
    } catch (error) {
      if (signal.aborted) return;
      busy = false;
      update();
      hint.textContent = error.message;
    }
  }

  list.setAttribute('role','listbox');
  list.setAttribute('aria-multiselectable','true');
  for (const row of rows) {
    row.setAttribute('role','option');
    row.setAttribute('aria-selected','false');
    row.tabIndex = -1;
  }
  // Native text selection made before opening the assistant can seed the picker.
  const selection = window.getSelection();
  if (selection.rangeCount && !selection.isCollapsed && list.contains(selection.anchorNode)
      && list.contains(selection.focusNode)) {
    const nativeRange = selection.getRangeAt(0);
    const chosen = rows.filter(row => nativeRange.intersectsNode(row));
    if (chosen.length <= MAX_PICK) chosen.forEach(row => mark(row, true));
    selection.removeAllRanges();
  }
  const visible = list.getBoundingClientRect();
  const first = [...selected][0] || rows.find(row => row.getBoundingClientRect().bottom > visible.top + 6) || rows[0];
  first.focus({preventScroll:true});
  update();

  list.addEventListener('pointerdown', event => {
    const row = event.target.closest('[data-line]');
    if (!row || busy || event.button !== 0) return;
    if (event.pointerType === 'touch') return; // keep native scroll, tap via click
    event.preventDefault();
    row.focus({preventScroll:true});
    const extend = event.shiftKey && anchor;
    if (!extend) anchor = row;
    drag = {before:new Set(selected), add:!!extend || !selected.has(row), last:row};
    range(anchor, row, drag.before, drag.add);
    list.setPointerCapture(event.pointerId);
  }, {signal});
  list.addEventListener('pointermove', event => {
    if (!drag || busy) return;
    const row = document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-line]');
    if (!row || !list.contains(row) || row === drag.last) return;
    drag.last = row;
    range(anchor, row, drag.before, drag.add);
  }, {signal});
  list.addEventListener('lostpointercapture', () => { drag = null; }, {signal});
  list.addEventListener('click', event => {
    const row = event.target.closest('[data-line]');
    if (!row || busy || (event.detail && event.pointerType !== 'touch')) return;
    anchor = row;
    range(row, row, selected, !selected.has(row));
  }, {signal});
  window.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopImmediatePropagation();
      cancel();
      return;
    }
    if (busy || !list.contains(event.target)) return;
    const row = event.target.closest('[data-line]') || first;
    if (event.key === 'Enter') attach();
    else if (event.key === ' ') {
      anchor = row;
      range(row, row, selected, !selected.has(row));
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const next = rows[rows.indexOf(row) + (event.key === 'ArrowDown' ? 1 : -1)];
      if (!next) return;
      if (event.shiftKey) range(anchor ||= row, next, selected, true);
      next.focus();
    } else return;
    event.preventDefault();
  }, {capture:true, signal});
  bar.querySelector('[data-cancel]').addEventListener('click', cancel, {signal});
  confirm.addEventListener('click', attach, {signal});
  modal.addEventListener('close', cancel, {once:true,signal});
  return cancel;
}
