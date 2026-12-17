// Shared player-page services. Importing them must not start the application.
import { item } from '../shared/items.js';

const $ = (selector, root = document) => root.querySelector(selector);
const modal = $('#modal');

const state = {
  user: null,
  view: 'feed',
  page: 1,
  category: 'all',
  filters: {},
  posts: [],
  modSlug: '',
};
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );

// Only the application owns the login screen and the teardown of a session.
let showLogin;
let sessionVersion = 0;
export function setSession(user) {
  sessionVersion += 1;
  state.user = user;
}
export function onSessionExpired(handler) {
  showLogin = handler;
}

let toastTimer;
function toast(message) {
  // A modal dialog is in the browser's top layer, above the page-level toast.
  if (modal.open) {
    modal.querySelector('.modal-toast')?.remove();
    const feedback = document.createElement('div');
    feedback.className = 'modal-toast';
    feedback.setAttribute('role', 'status');
    feedback.textContent = message;
    modal.append(feedback);
    setTimeout(() => feedback.remove(), 4000);
    return;
  }
  $('#toast').textContent = message;
  $('#toast').style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('#toast').style.display = 'none'), 3200);
}
async function api(path, options = {}) {
  if (document.documentElement.dataset.service === 'cloud' && /^\/(launch|worlds|coop)\//.test(path)) {
    throw new Error('此功能需要访问你的游戏目录，请在本机客户端打开。');
  }
  const startedIn = sessionVersion;
  const config = {
    ...options,
    credentials: 'same-origin',
    headers: { ...options.headers },
  };
  if (options.body && !(options.body instanceof FormData)) {
    config.headers['Content-Type'] = 'application/json';
    config.body = JSON.stringify(options.body);
  }
  const response = await fetch('/api' + path, config);
  const result = await response.json();
  // An expired response from the previous player must not log the new one
  // out. Do not return another player's successful response to the current view.
  if (startedIn !== sessionVersion) throw new Error('登录账号已切换');
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      setSession(null);
      modal.close();
      showLogin?.();
    }
    throw new Error(
      typeof result.detail === 'string' ? result.detail : '输入格式有误，请检查长度、格式和必填项',
    );
  }
  return result;
}

function openModal(title, body, glyph) {
  modal.innerHTML = `<div class="modal-head"><h2 id="dialog-heading">${glyph ? item(glyph, 24) : ''}${esc(title)}</h2><button id="close-modal" aria-label="关闭">×</button></div>${body}`;
  modal.setAttribute('aria-labelledby', 'dialog-heading');
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  $('#close-modal').onclick = () => modal.close();
  return { modal, heading: modal.querySelector('#dialog-heading') };
}

export { $, api, esc, modal, openModal, state, toast };
