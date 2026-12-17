import {item as sprite} from '../shared/items.js';
import { api, esc, openModal, toast, state } from '../app/player-client.js';
import { openFriendPicker } from '../social/friend-picker.js';
import { avatarUrl } from '../shared/avatars.js';

let drawer = null;
let focusBeforeChat = null;
let poller = null;
let active = null;
const drafts = new Map();
let lastMessages = [];
let lastMembers = [];
let searchTerm = '';

const portrait = (uid) => avatarUrl(uid);

function modIcon(mod) {
  const icon = mod.icon || '';
  if (/^(\/static\/images\/|https:\/\/cdn\.modrinth\.com\/)/.test(icon)) {
    return `<img src="${esc(icon)}" alt="">`;
  }
  return `<span class="ph">${esc((mod.title || mod.slug || '?').slice(0, 1))}</span>`;
}

function collectMembers(data) {
  const rows = [];
  if (data.room?.members) rows.push(...data.room.members);
  if (data.friend) rows.push(data.friend);
  if (state.user) rows.push(state.user);
  const seen = new Set();
  return rows.filter((row) => {
    if (!row?.nickname || seen.has(row.nickname)) return false;
    seen.add(row.nickname);
    return true;
  });
}

function highlight(body) {
  const safe = esc(body);
  const names = lastMembers
    .map((m) => esc(m.nickname || ''))
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (!names.length) return safe;
  return safe.replace(new RegExp(`@(${names.join('|')})`, 'g'), '<span class="mention">@$1</span>');
}

function packCard(message) {
  const payload = message.payload || {};
  const mods = payload.mods || [];
  const shaders = payload.shaders || [];
  const render = (item, shader) => `<li>${modIcon(item)}<span class="mod-title">${esc(item.title || item.slug)}</span>
    <small>${shader ? '光影 · ' : ''}${esc(item.version || '')}</small></li>`;
  return `<div class="msg-card shared-pack">
    <div class="msg-card-head"><b>${esc(payload.label || '整合包分享')}</b>
      <span class="tag">${mods.length} Mod · ${shaders.length} 光影</span></div>
    <div class="msg-card-body">
      ${message.sender_name ? `<small class="muted-note">来自 ${esc(message.sender_name)}</small>` : ''}
      ${payload.pack_tags?.length ? `<div class="pack-tag-list">${payload.pack_tags.map(tag=>`<span># ${esc(tag)}</span>`).join('')}</div>` : ''}
      ${payload.note ? `<p class="muted-note">${esc(payload.note)}</p>` : ''}
      <ul>${shaders.map(m => render(m, true)).join('')}${mods.map(m => render(m, false)).join('')}</ul>
      ${message.mine
        ? '<small class="muted-note">已发出</small>'
        : `<div class="msg-card-actions">
             <button class="small" data-import="${message.id}" ${message.preset_id ? 'disabled' : ''}>${message.preset_id ? '已存为方案' : '接收为方案'}</button>
             <button class="small ghost" data-compare="${message.id}">对比差异</button>
           </div>`}
    </div>
  </div>`;
}

function conflictCard(message) {
  const payload = message.payload || {};
  const issues = payload.issues || [];
  const summary = payload.summary || {};
  const rows = issues
    .map(
      (issue) => `<li><b>${esc(issue.a_title || issue.a || '?')} × ${esc(issue.b_title || issue.b || '?')}</b>
        <small>${issue.drop ? `导入时先移除 ${esc(issue.drop_title || issue.drop)}` : '需要在草稿中二选一'}</small></li>`,
    )
    .join('');
  return `<div class="msg-card conflict-card">
    <div class="msg-card-head"><b>${esc(payload.label || '冲突报告')}</b><span class="tag">${issues.length} 组待处理</span></div>
    <div class="msg-card-body">
      <ul>${rows || '<li><span class="mod-title">没有具体冲突项</span></li>'}</ul>
      ${payload.detail ? `<p class="muted-note">${esc(payload.detail)}</p>` : ''}
      <p class="muted-note">草稿 ${summary.mods || 0} 个组件 · 草稿内冲突 ${summary.draft_conflicts || 0} 组</p>
      ${message.mine
        ? '<small class="muted-note">已发出 · 朋友可以按建议处理</small>'
        : `<div class="msg-card-actions">
             <button class="small" data-conflict-import="${message.id}">导入并预检</button>
             <button class="small ghost" data-compare="${message.id}">对比我的草稿</button>
             <button class="small ghost" data-open-graph>查看冲突图</button>
           </div>`}
    </div>
  </div>`;
}

function inviteCard(message) {
  const payload = message.payload || {};
  const status = message.status || '';
  const address = payload.address || '';
  const localOnly = /^(127\.|localhost|::1|0:0:0:0:0:0:0:1)/i.test(address);
  const rawLabel = status === 'accepted' ? '已接受' : status === 'declined' ? '已拒绝' : active?.kind === 'room' ? '群内公告' : '等待回应';
  const label = localOnly ? `本机测试 · ${rawLabel}` : rawLabel;
  const actions = localOnly
    ? '<span class="msg-status">请使用联机大厅重新生成可访问地址</span>'
    : active?.kind === 'dm' && !message.mine && status === 'pending'
      ? `<span class="issue-actions">
           <button class="small" data-answer="accept" data-mid="${message.id}">接受</button>
           <button class="small ghost" data-answer="decline" data-mid="${message.id}">拒绝</button>
         </span>`
      : `<span class="msg-status ${status === 'accepted' ? 'ok' : ''}">${label}</span>`;
  const addressRow = localOnly
    ? `<div class="invite-row"><code>${esc(address)}</code>
         <button class="small ghost" data-coop-lobby>打开联机大厅</button></div>
       <p class="invite-warning">127.0.0.1 只会指向玩家自己的电脑，好友无法加入。请安装 Radmin VPN 或改用局域网地址。</p>`
    : `<div class="invite-row"><code>${esc(address)}</code>
         <button class="small ghost" data-copy="${esc(address)}">复制地址</button></div>`;
  return `<div class="msg-card">
    <div class="msg-card-head"><b>联机邀请</b><span class="tag">${label}</span></div>
    <div class="msg-card-body">
      ${addressRow}
      ${payload.note ? `<p class="muted-note">${esc(payload.note)}</p>` : ''}
      ${actions}
    </div>
  </div>`;
}

function pinButton(message) {
  const pinned = !!message.payload?.pinned;
  const label=pinned?'取消置顶':'置顶';
  return `<button class="msg-pin" data-pin="${message.id}" title="${label}" aria-label="${label}" aria-pressed="${pinned}">${sprite('pin',17)}</button>`;
}

function bubble(message) {
  const side = message.mine ? 'mine' : 'theirs';
  const pinned = message.payload?.pinned ? ' pinned' : '';
  if (message.kind === 'text') {
    const who = active?.kind === 'room' && !message.mine ? `<small class="msg-who">${esc(message.sender_name || '')}</small>` : '';
    return `<div class="msg ${side}${pinned}">${who}${highlight(message.body)}${pinButton(message)}</div>`;
  }
  const card =
    message.kind === 'pack'
      ? packCard(message)
      : message.kind === 'conflict'
        ? conflictCard(message)
        : inviteCard(message);
  return `<div class="msg ${side} card${pinned}">${card}${pinButton(message)}</div>`;
}

const base = () => (active.kind === 'room' ? `/rooms/${active.id}` : `/chat/${active.id}`);

function queueKey() {
  // Legacy queues have no sender identity. Never show them to a signed-in user.
  return `blockatlas-chat-queue:${state.user.id}:${base()}`;
}

function loadQueue(key = queueKey()) {
  try {
    return JSON.parse(localStorage.getItem(key) || '[]');
  } catch {
    return [];
  }
}

function saveQueue(items, key = queueKey()) {
  try {
    if (items.length) localStorage.setItem(key, JSON.stringify(items));
    else localStorage.removeItem(key);
  } catch {
    /* storage may be unavailable; the in-memory render still works */
  }
}

function pendingBubble(item) {
  const failed = item.status === 'failed';
  return `<div class="msg ${failed ? 'failed' : 'sending'}">
    <span class="queued-state">${failed ? '发送失败' : '发送中…'}</span>
    <div class="queued-body">${highlight(item.body)}</div>
    <span class="queued-actions">
      ${failed ? `<button class="small ghost" data-retry="${item.id}">重试</button>` : ''}
      <button class="small ghost" data-drop-queue="${item.id}">丢弃</button>
    </span>
  </div>`;
}

function renderMessages(keepPosition=false) {
  if (!drawer || !active) return;
  const log = drawer.querySelector('#chat-log');
  const needle = searchTerm.trim().toLowerCase();
  const visible = lastMessages.filter((message) => {
    if (!needle) return true;
    const { body, sender_name, payload = {} } = message;
    return [body, sender_name, payload.label, payload.note, payload.address, payload.detail,
      ...(payload.shaders || []).map((shader) => shader.title || shader.slug),
      ...(payload.mods || []).map((mod) => mod.title || mod.slug),
      ...(payload.issues || []).flatMap((issue) => [issue.a_title, issue.b_title])]
      .some((text) => typeof text === 'string' && text.toLowerCase().includes(needle));
  });
  const ordered = [...visible].sort(
    (a, b) => Number(!!b.payload?.pinned) - Number(!!a.payload?.pinned),
  );
  let markup = ordered.length
    ? ordered.map(bubble).join('')
    : needle ? '<p class="hint">未找到匹配的消息。</p>'
    : '<p class="hint">还没有消息。可以发一句话，或者从工作台分享一个整合包。</p>';
  const queued = loadQueue().filter((item) => item.base === base() && item.body.toLowerCase().includes(needle));
  if (queued.length) markup+=queued.map(pendingBubble).join('');
  if (log.rendered===markup) return;
  const wasReading=keepPosition && log.scrollHeight-log.scrollTop-log.clientHeight>32;
  const position=log.scrollTop;
  log.rendered=markup;
  log.innerHTML=markup;
  log.scrollTop=wasReading?position:log.scrollHeight;
}

async function openGraphFromCard() {
  const { openConflictGraph } = await import('../packs/conflicts.js');
  await openConflictGraph();
}

async function handleLogClick(event) {
  const button = event.target.closest(
    'button[data-import],button[data-compare],button[data-answer],button[data-copy],' +
      'button[data-coop-lobby],button[data-pin],button[data-conflict-import],button[data-open-graph],' +
      'button[data-retry],button[data-drop-queue]',
  );
  if (!button || !active) return;
  try {
    if (button.hasAttribute('data-coop-lobby')) {
      closeChat();
      location.hash = '#coop';
      return;
    }
    if (button.dataset.import) {
      button.disabled = true;
      try {
        const result = await api(`${base()}/pack/${button.dataset.import}/import`, { method: 'POST' });
        button.textContent = '已存为方案';
        toast(`已存入工作台方案「${result.name}」`);
        await document.querySelector('#pack-presets-bar')?.refreshPresets?.();
        if (button.isConnected) await refresh();
      } catch (error) {
        button.disabled = false;
        throw error;
      }
      return;
    }
    if (button.dataset.compare) {
      await openCompare(button.dataset.compare);
      return;
    }
    if (button.dataset.answer) {
      await api(`${base()}/invite/${button.dataset.mid}/respond`, {
        method: 'POST',
        body: { action: button.dataset.answer },
      });
      await refresh();
      return;
    }
    if (button.dataset.copy) {
      await navigator.clipboard.writeText(button.dataset.copy);
      toast('地址已复制');
      return;
    }
    if (button.dataset.pin) {
      await api(`${base()}/pin/${button.dataset.pin}`, { method: 'POST' });
      await refresh();
      return;
    }
    if (button.dataset.conflictImport) {
      const result = await api(`${base()}/conflict/${button.dataset.conflictImport}/import`, {
        method: 'POST',
      });
      const check = result.check || {};
      toast(`${result.last || '已导入'} · 预检冲突 ${check.draft_conflicts || 0} 组`);
      if (check.draft_conflicts) await openGraphFromCard();
      else await refresh();
      return;
    }
    if (button.hasAttribute('data-open-graph')) {
      await openGraphFromCard();
      return;
    }
    if (button.dataset.retry) {
      const id = Number(button.dataset.retry);
      const item = loadQueue().find((q) => q.id === id);
      if (item && item.base === base()) await deliverText(item);
      return;
    }
    if (button.dataset.dropQueue) {
      saveQueue(loadQueue().filter((q) => q.id !== Number(button.dataset.dropQueue)));
      renderMessages();
    }
  } catch (error) {
    toast(error.message);
  }
}

function updateMentionPicker(input) {
  const picker = drawer.querySelector('#mention-picker');
  const position = input.selectionStart ?? input.value.length;
  const before = input.value.slice(0, position);
  const match = before.match(/(^|\s)@([^\s@]*)$/);
  if (!match) {
    picker.hidden = true;
    picker.innerHTML = '';
    return;
  }
  const fragment = match[2].toLowerCase();
  const names = lastMembers
    .filter((m) => m.nickname && m.nickname.toLowerCase().startsWith(fragment))
    .slice(0, 6);
  if (!names.length) {
    picker.hidden = true;
    picker.innerHTML = '';
    return;
  }
  picker.hidden = false;
  picker.innerHTML = names
    .map((m) => `<button type="button" data-mention="${esc(m.nickname)}">@${esc(m.nickname)}</button>`)
    .join('');
  picker.querySelectorAll('[data-mention]').forEach((candidate) => {
    candidate.onclick = () => {
      const name = candidate.dataset.mention;
      const tail = before.slice(0, before.length - match[2].length - 1);
      const next = `${tail}@${name} ${input.value.slice(position)}`;
      input.value = next;
      input.focus();
      input.setSelectionRange(next.length, next.length);
      picker.hidden = true;
    };
  });
}

function ensureDrawer() {
  if (drawer) return drawer;
  drawer = document.createElement('aside');
  drawer.className = 'chat-drawer';
  drawer.tabIndex=-1;
  drawer.inert=true;
  drawer.setAttribute('aria-label', '聊天');
  drawer.innerHTML = `
    <header>
      <span class="chat-avatar" id="chat-avatar"></span>
      <span class="chat-who"><strong id="chat-name">好友</strong><small id="chat-sub">好友 · 消息仅彼此可见</small></span>
      <button class="chat-close" type="button" aria-label="关闭聊天" title="关闭">×</button>
    </header>
    <div class="chat-search-row"><input type="search" class="chat-search" placeholder="搜索此会话" aria-label="搜索消息"></div>
    <div class="chat-log" id="chat-log" role="log" aria-label="消息记录"></div>
    <div class="chat-tools">
      <button class="small ghost" type="button" data-share>${sprite("bench",18)}分享整合包</button>
      <button class="small ghost" type="button" data-invite aria-controls="chat-invite-form" aria-expanded="false">${sprite("coop",18)}邀请联机</button>
    </div>
    <div class="mention-picker" id="mention-picker" hidden></div>
    <form class="chat-invite-form" id="chat-invite-form" hidden>
      <input name="address" placeholder="服务器地址，例如 127.0.0.1:25565" maxlength="120" required>
      <input name="note" placeholder="备注（可选）" maxlength="200">
      <button class="small">发送邀请</button>
    </form>
    <form class="chat-compose" id="chat-compose">
      <input name="body" aria-label="消息内容" placeholder="输入消息…" maxlength="1000" autocomplete="off" required>
      <button>发送</button>
    </form>`;
  document.body.appendChild(drawer);
  drawer.querySelector('.chat-close').onclick = closeChat;
  document.addEventListener('keydown',event=>{
    if(event.key!=='Escape'||event.isComposing||event.defaultPrevented||!active)return;
    if(document.querySelector('dialog[open],#notif-panel:not([hidden]),#player-pouch:not([hidden]),body.rail-open'))return;
    event.preventDefault();
    const picker=drawer.querySelector('#mention-picker');
    const invite=drawer.querySelector('#chat-invite-form');
    if(!picker.hidden)picker.hidden=true;
    else if(!invite.hidden){
      invite.hidden=true;
      const trigger=drawer.querySelector('[data-invite]');
      trigger.setAttribute('aria-expanded','false');
      trigger.focus();
    }else closeChat();
  });
  drawer.querySelector('[data-share]').onclick = shareCurrent;
  drawer.querySelector('[data-invite]').onclick = () => {
    const form = drawer.querySelector('#chat-invite-form');
    form.hidden = !form.hidden;
    drawer.querySelector('[data-invite]').setAttribute('aria-expanded',String(!form.hidden));
    if (!form.hidden) form.querySelector('input').focus();
  };
  drawer.querySelector('#chat-log').addEventListener('click', handleLogClick);
  drawer.querySelector('.chat-search').oninput = (event) => {
    searchTerm = event.target.value;
    renderMessages();
  };
  drawer.querySelector('#chat-compose input[name="body"]').addEventListener('input', (event) => {
    updateMentionPicker(event.target);
  });
  drawer.querySelector('#chat-invite-form').onsubmit = sendInvite;
  drawer.querySelector('#chat-compose').onsubmit = sendText;
  return drawer;
}

async function refresh() {
  if (!active) return;
  const conversation = active;
  // A slow poll must not overwrite a newer response after a send or pin.
  const request = (conversation.request || 0) + 1;
  conversation.request = request;
  const data = await api(base());
  if (conversation !== active || request < conversation.rendered) return;
  conversation.rendered = request;
  if (data.room) {
    const { id, name, members } = data.room;
    if (name !== active.title) {
      active.title = name;
      paintHeader(`<span class="chat-avatar-letter">${esc(name.slice(0, 1))}</span>`, name, '群聊');
    }
    const label = document.querySelector(`.room-chip[data-room="${id}"] small`);
    if (label) label.textContent = `${members.length} 人`;
  } else {
    document.querySelector(`[data-chat="${active.id}"] .unread-dot`)?.remove();
  }
  lastMessages = data.messages || [];
  lastMembers = collectMembers(data);
  renderMessages(true);
}

function paintHeader(avatarHtml, title, subtitle, profileHref = '') {
  const slot = drawer.querySelector('#chat-avatar');
  const nameEl = drawer.querySelector('#chat-name');
  if (profileHref) {
    const safeHref = esc(profileHref);
    slot.innerHTML = `<a class="chat-profile-link" href="${safeHref}" aria-label="查看${esc(title || '好友')}的主页">${avatarHtml}</a>`;
    nameEl.innerHTML = `<a class="chat-profile-link" href="${safeHref}">${esc(title || '好友')}</a>`;
    drawer.querySelectorAll('.chat-profile-link').forEach((link) => {
      link.addEventListener('click', () => closeChat());
    });
  } else {
    slot.innerHTML = avatarHtml;
    nameEl.textContent = title || '好友';
  }
  drawer.querySelector('#chat-sub').textContent = subtitle || '';
}

function startPolling() {
  clearInterval(poller);
  poller = setInterval(() => refresh().catch(() => {}), 3000);
}

function resetConversation() {
  clearInterval(poller);
  poller = null;
  if (!state.user) drafts.clear();
  searchTerm = '';
  lastMessages = [];
  lastMembers = [];
  if (drawer) {
    const compose = drawer.querySelector('#chat-compose');
    const invite = drawer.querySelector('#chat-invite-form');
    if (active && state.user) {
      const body = compose.elements.body.value;
      const { address, note } = invite.elements;
      if (body || address.value || note.value) {
        drafts.set(queueKey(), { body, address: address.value, note: note.value, hidden: invite.hidden });
      } else {
        drafts.delete(queueKey());
      }
    }
    const log=drawer.querySelector('#chat-log');
    log.replaceChildren();
    delete log.rendered;
    compose.reset();
    invite.reset();
    invite.hidden = true;
    drawer.querySelector('.chat-search').value = '';
    drawer.querySelector('#mention-picker').replaceChildren();
    drawer.querySelector('#mention-picker').hidden = true;
  }
}

function restoreDraft() {
  const draft = drafts.get(queueKey());
  if (!draft) return;
  drawer.querySelector('#chat-compose').elements.body.value = draft.body;
  const invite = drawer.querySelector('#chat-invite-form');
  invite.elements.address.value = draft.address;
  invite.elements.note.value = draft.note;
  invite.hidden = draft.hidden;
}

function revealChat(){
  if(!drawer.contains(document.activeElement))focusBeforeChat=document.activeElement;
  drawer.inert=false;
  drawer.classList.add('open');
  const invite=drawer.querySelector('#chat-invite-form');
  drawer.querySelector('[data-invite]').setAttribute('aria-expanded',String(!invite.hidden));
  const field=invite.hidden?drawer.querySelector('#chat-compose input'):invite.querySelector('input');
  (matchMedia('(pointer:fine)').matches?field:drawer).focus({preventScroll:true});
}

export async function openChat(uid, nickname) {
  if (!uid || !state.user) return;
  ensureDrawer();
  resetConversation();
  active = { kind: 'dm', id: Number(uid), title: nickname };
  restoreDraft();
  const conversation = active;
  paintHeader(`<img src="${esc(portrait(uid))}" alt="" width="36" height="36">`, nickname, '好友 · 消息仅彼此可见', `#player/${Number(uid)}`);
  revealChat();
  try {
    await refresh();
  } catch (error) {
    toast(error.message);
    return;
  }
  if (active === conversation) startPolling();
}

export async function openRoom(rid, name) {
  if (!rid || !state.user) return;
  ensureDrawer();
  resetConversation();
  active = { kind: 'room', id: Number(rid), title: name };
  restoreDraft();
  const conversation = active;
  paintHeader(`<span class="chat-avatar-letter">${esc((name || '群').slice(0, 1))}</span>`, name, '群聊');
  revealChat();
  try {
    await refresh();
  } catch (error) {
    toast(error.message);
    return;
  }
  if (active === conversation) startPolling();
}

export function closeChat() {
  resetConversation();
  active = null;
  if (!drawer)return;
  const restore=drawer.contains(document.activeElement);
  drawer.classList.remove('open');
  drawer.inert=true;
  if (restore && focusBeforeChat?.isConnected)focusBeforeChat.focus({preventScroll:true});
  focusBeforeChat=null;
}

async function sendText(event) {
  event.preventDefault();
  const input = event.target.body;
  const body = input.value.trim();
  if (!body || !active) return;
  input.value = '';
  drawer.querySelector('#mention-picker').hidden = true;
  await deliverText({ id: Date.now(), base: base(), body });
}

async function deliverText(item) {
  // Keep writes bound to the sender and conversation even if the drawer changes.
  const conversation = active;
  const key = queueKey();
  const others = () => loadQueue(key).filter((q) => q.id !== item.id);
  saveQueue([...others(), { ...item, status: 'sending' }], key);
  renderMessages();
  try {
    await api(item.base, { method: 'POST', body: { body: item.body } });
  } catch (error) {
    saveQueue(loadQueue(key).map((q) => (q.id === item.id ? { ...q, status: 'failed' } : q)), key);
    if (active === conversation) {
      renderMessages();
      toast('发送失败，已保留；可点「重试」');
    }
    return;
  }
  saveQueue(others(), key);
  if (active === conversation) {
    renderMessages();
    await refresh().catch(() => toast('消息已发出，暂时无法刷新会话'));
  }
}

async function sendInvite(event) {
  event.preventDefault();
  const conversation = active;
  try {
    await api(`${base()}/invite`, {
      method: 'POST',
      body: { address: event.target.address.value.trim(), note: event.target.note.value.trim() },
    });
    if (active !== conversation) return;
    event.target.reset();
    event.target.hidden = true;
    await refresh();
  } catch (error) {
    toast(error.message);
  }
}

function diffRow(mod, badge, kind = '') {
  return `<li class="${kind}">${modIcon(mod)}<span class="mod-title">${esc(mod.title || mod.slug)}</span>${badge}</li>`;
}

async function openCompare(mid) {
  const conversation = active;
  const url = `${base()}/pack/${mid}`;
  const data = await api(`${url}/compare`);
  if (conversation !== active) return;
  const shaderNames = rows => rows.map(row => esc(row.title || row.slug)).join('、') || '无';
  const risky = new Set(data.risks.flatMap((e) => [e.a, e.b]));
  const missing = data.only_theirs.map((m) =>
    diffRow(m, `<small>${esc(m.version || '')}</small>${risky.has(m.slug) ? '<span class="diff-risk">会冲突</span>' : ''}`),
  );
  const extra = data.only_mine.map((m) => diffRow(m, '<span class="diff-tag">仅我有</span>'));
  const versions = data.version_diff.map(
    (m) => diffRow(m, `<small>${esc(m.mine_version)} → ${esc(m.theirs_version)}</small>`, 'diff-version'),
  );
  const safe = data.only_theirs.filter((m) => !risky.has(m.slug));
  const warns = data.risks.map(
    (e) => `<li>${esc(e.a_title)} × ${esc(e.b_title)}</li>`,
  );
  openModal(
    '整合包对比',
    `<div class="diff-compare">
       <p class="hint">「${esc(data.label)}」有 ${data.theirs_count} 个 Mod，当前草稿有 ${data.mine_count} 个。</p>
       ${data.their_shaders.length || data.my_shaders.length ? `<section class="diff-col"><h4>光影包</h4>
         <p>对方 · ${shaderNames(data.their_shaders)}</p><p>草稿 · ${shaderNames(data.my_shaders)}</p>
         <small>接收方案可保留全部光影。下方的补齐只添加 Mod。</small></section>` : ''}
       <div class="diff-grid">
         <section class="diff-col"><h4>可补齐 · ${data.only_theirs.length}</h4>
           <ul class="diff-list">${missing.join('') || '<li class="diff-empty">没有缺的组件</li>'}</ul></section>
         <section class="diff-col"><h4>对方没有 · ${data.only_mine.length}</h4>
           <ul class="diff-list">${extra.join('') || '<li class="diff-empty">无</li>'}</ul></section>
       </div>
       ${versions.length ? `<section class="diff-col"><h4>版本不同 · ${versions.length}</h4><ul class="diff-list">${versions.join('')}</ul></section>` : ''}
       ${warns.length ? `<section class="diff-warn"><b>补齐后会有 ${warns.length} 处冲突</b><ul>${warns.join('')}</ul><small>可先补齐安全的 Mod，或到冲突图里处理后再补。</small></section>` : ''}
       <div class="modal-actions">
         <button class="ghost" id="diff-close">取消</button>
         <button id="diff-fill" ${safe.length ? '' : 'disabled'}>补齐 ${safe.length} 个安全 Mod</button>
       </div>
     </div>`,
  );
  const modalEl = document.querySelector('#modal');
  modalEl.querySelector('#diff-close').onclick = () => modalEl.close();
  modalEl.querySelector('#diff-fill').onclick = async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const result = await api(`${url}/fill`, {
        method: 'POST',
        body: { slugs: safe.map((m) => m.slug) },
      });
      modalEl.close();
      toast(result.last || '已补齐到草稿');
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  };
}

async function shareCurrent() {
  try {
    await api(`${base()}/pack`, { method: 'POST' });
    await refresh();
    toast('整合包已分享');
  } catch (error) {
    toast(error.message);
  }
}

export function openShareReplyTo(body) {
  const text = String(body || '').trim();
  if (!text) throw new Error('没有可分享的回复');
  return openFriendPicker({
    reply: text,
    onSent(id) {
      if (active && base() === '/chat/' + id) refresh().catch(() => {});
    },
  });
}

export async function openSharePackTo() {
  const user = state.user;
  const [contacts, groups] = await Promise.all([
    api('/friends'), api('/rooms').catch(() => []),
  ]);
  if (!user || state.user?.id !== user.id) return;
  const friends = contacts.filter(f => f.status === 'accepted');
  const rows = [
    ...friends.map(f => `<button type="button" class="small ghost" data-share-to="${f.other_id}">${sprite('friends',18)}${esc(f.nickname)}</button>`),
    ...groups.map(g => `<button type="button" class="small ghost" data-share-room="${g.id}">${sprite('chat',18)}群聊 · ${esc(g.name)}</button>`),
  ];
  const id = 'share-pack-dialog';
  if (document.getElementById(id)?.open) return;
  const dialog = document.createElement('dialog');
  dialog.id = id;
  dialog.className = 'share-dialog';
  dialog.setAttribute('aria-labelledby', id + '-title');
  dialog.innerHTML = `<div class="modal-head"><h2 id="${id}-title">分享整合包</h2>
    <button type="button" data-close aria-label="关闭">×</button></div>
    <p class="hint">分享当前草稿的 Mod 和光影包。已存方案会向好友附带名称和备注。</p>
    ${rows.length ? `<div class="share-list">${rows.join('')}</div>` : '<p class="hint">还没有可分享的对象，请先添加好友。</p>'}
    <p role="alert"></p>`;
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => dialog.remove();
  const buttons = dialog.querySelectorAll('.share-list button');
  buttons.forEach(button => {
    button.onclick = async () => {
      if (state.user?.id !== user.id) return dialog.close();
      buttons.forEach(b => { b.disabled = true; });
      const target = button.dataset.shareTo ? `/chat/${button.dataset.shareTo}` : `/rooms/${button.dataset.shareRoom}`;
      try {
        await api(target + '/pack', {method:'POST'});
        dialog.close();
        toast('已发送给 ' + button.textContent.trim());
        if (active && base() === target) refresh().catch(() => {});
      } catch (error) {
        buttons.forEach(b => { b.disabled = false; });
        dialog.querySelector('[role=alert]').textContent = error.message;
      }
    };
  });
  document.body.append(dialog);
  dialog.showModal();
}

export function openCreateRoom(onCreated) {
  return openFriendPicker({
    async onCreated(room) {
      await openRoom(room.id, room.name);
      onCreated?.();
    },
  });
}
