import {item} from '../shared/items.js';
import {textSelection} from './assistant-picker.js';
import {logReference} from '../launch/launch-log.js';

const protectedFields = 'input[type=password],[autocomplete*="password"],[name=key],[name=token],#personal-model-dialog,#admin-models,.model-form';

// Snapshot the selection while the browser still owns it. Opening the assistant
// focuses its composer, which clears both document and input selections.
function selectionAt(target) {
  if (target.matches('input,textarea')) {
    const {selectionStart:start, selectionEnd:end, value} = target;
    if (start == null || target.disabled) return null;
    return {field:target, start, end, value, text:value.slice(start,end)};
  }
  const selection = window.getSelection();
  const range = selection?.rangeCount && !selection.isCollapsed ? selection.getRangeAt(0) : null;
  if (!range?.intersectsNode(target)) return {text:''};
  if ([...document.querySelectorAll(protectedFields)].some(el => range.intersectsNode(el))) return null;
  const log = document.querySelector('#lv-log-text');
  if (log && range.intersectsNode(log)) {
    const rows = [...log.children].filter(row => range.intersectsNode(row));
    return {text:selection.toString(), log:log.closest('#lv-log-wrap'), rows};
  }
  return {text:selection.toString()};
}

async function paste({field, value, start, end}, signal) {
  let inserted;
  try { inserted = await navigator.clipboard.readText(); }
  catch { throw Error('无法读取剪贴板，请用 Ctrl+V 粘贴。'); }
  if (signal.aborted || !field.isConnected || !inserted) return;
  if (field.disabled || field.readOnly || field.value !== value) throw Error('输入内容已变更，请重新粘贴。');
  if (field.maxLength >= 0 && value.length - (end-start) + inserted.length > field.maxLength)
    throw Error(`粘贴后将超过 ${field.maxLength} 字，请先缩短文字。`);
  field.focus({preventScroll:true});
  field.setRangeText(inserted, start, end, 'end');
  field.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'insertFromPaste', data:inserted}));
}

// A modal makes the rest of the document inert. Reuse the assistant rather
// than closing the player's dialog, losing their work or spawning a second UI.
function attachToDialog(dialog, signal) {
  const root = document.querySelector('#assistant-root');
  if (!dialog?.open || !root || dialog.contains(root)) return;
  const previous = root.parentElement;
  dialog.append(root);
  dialog.addEventListener('close', () => {
    if (root.parentElement !== dialog) return;
    const restore = previous?.isConnected && !previous.matches('dialog:not([open])');
    (restore ? previous : document.body).append(root);
  }, {once:true, signal});
}

export function bindQuoteMenu({signal, compose, toast}) {
  let menu, previousFocus;
  const capture = {capture:true, signal};
  function close(restore=false) {
    if (!menu) return;
    menu.remove();
    menu = null;
    if (restore && previousFocus?.isConnected) previousFocus.focus({preventScroll:true});
    previousFocus = null;
  }
  function open(event, keyboard=false) {
    const target = event.target;
    if (event.defaultPrevented || menu?.contains(target) || document.querySelector('#assistant-root.is-picking')) return;
    close();
    // Keep native handling for credentials, complex editors and media controls.
    if (!(target instanceof Element) || target.closest(protectedFields+',select,[contenteditable],.orb-crop,.orb-gallery')) return;
    const selection = selectionAt(target);
    if (!selection || (!selection.text && target.closest('a[href],img,video,audio,.vt-player'))) return;
    event.preventDefault();
    event.stopPropagation();
    const {text, field, log, rows} = selection;
    const dialog = target.closest('dialog[open]');
    const scope = target.closest('#lv-log-text,#assistant-window,dialog[open],#content') || target;
    const actions = {
      copy: async () => {
        try { await navigator.clipboard.writeText(text); }
        catch { throw Error('无法写入剪贴板，请用 Ctrl+C 复制。'); }
      },
      paste: () => paste(selection, signal),
      select: () => {
        if (field) { field.focus({preventScroll:true}); field.select(); }
        else window.getSelection().selectAllChildren(scope);
      },
      quote: async () => {
        const ref = log ? await logReference(log, rows, signal) : textSelection(text);
        if (signal.aborted || (dialog && !dialog.open)) return;
        attachToDialog(dialog, signal);
        await compose('', ref);
      },
    };
    const row = (key, label, icon, shortcut, enabled) =>
      `<button type="button" role="menuitem" data-action="${key}" ${enabled?'':'disabled'}>
        ${item(icon,18)}${label}<kbd aria-hidden="true">${shortcut}</kbd></button>`;
    previousFocus = document.activeElement;
    menu = document.createElement('div');
    menu.id = 'orb-quote-menu';
    menu.setAttribute('role','menu');
    menu.setAttribute('aria-label','文字操作');
    menu.popover = 'manual';
    menu.innerHTML = row('copy','复制','chat','Ctrl+C',text) +
      row('paste','粘贴','edit','Ctrl+V',field && !field.readOnly) +
      row('select','全选','all','Ctrl+A',true) +
      row('quote',log?'引用日志行':'引用','ai','工坊助手',text.trim());
    menu.onmousedown = e => e.preventDefault();
    menu.oncontextmenu = e => e.preventDefault();
    menu.onclick = async e => {
      e.stopPropagation();
      const button = e.target.closest('button:enabled');
      if (!button) return;
      close();
      try { await actions[button.dataset.action](); }
      catch (error) { if (!signal.aborted) toast(error.message); }
    };
    (dialog || document.fullscreenElement || document.body).append(menu);
    menu.showPopover?.();
    const rect = keyboard && text && !field ? window.getSelection().getRangeAt(0).getBoundingClientRect() :
      keyboard ? target.getBoundingClientRect() : null;
    const x = rect?.left ?? event.clientX, y = rect?.bottom ?? event.clientY;
    menu.style.left = Math.max(4, Math.min(x, document.documentElement.clientWidth-menu.offsetWidth-4))+'px';
    menu.style.top = Math.max(4, Math.min(y, innerHeight-menu.offsetHeight-4))+'px';
    if (keyboard) menu.querySelector('button:enabled').focus({preventScroll:true});
  }
  document.addEventListener('contextmenu', event => {
    if (!event.shiftKey) open(event);
  }, capture);
  document.addEventListener('pointerdown', e => { if (!menu?.contains(e.target)) close(); }, capture);
  window.addEventListener('keydown', event => {
    const key = event.key;
    if (key === 'ContextMenu' || (event.shiftKey && key === 'F10')) return open(event,true);
    if (!menu) return;
    if (key === 'Tab') { close(true); return; }
    if (!['Escape','ArrowUp','ArrowDown','Home','End','Enter',' '].includes(key)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (key === 'Escape') return close(true);
    const buttons = [...menu.querySelectorAll('button:enabled')];
    const index = buttons.indexOf(document.activeElement);
    if (key === 'Enter' || key === ' ') return buttons[index]?.click();
    const next = key === 'Home' ? 0 : key === 'End' ? -1 : key === 'ArrowUp' ? Math.max(index,0)-1 : index+1;
    buttons[(next + buttons.length) % buttons.length].focus({preventScroll:true});
  }, capture);
  for (const type of ['scroll','resize','blur','hashchange']) {
    window.addEventListener(type, e => { if (!(e.target instanceof Node && menu?.contains(e.target))) close(); }, {capture:type==='scroll',signal});
  }
  document.addEventListener('close', () => close(), capture);
  signal.addEventListener('abort', () => close(), {once:true});
}
