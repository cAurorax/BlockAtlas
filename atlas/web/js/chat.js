import { api, esc, openModal, toast, state } from './app.js';
import { avatarUrl } from './avatars.js';

let drawer = null;
let poller = null;
let active = null;
let lastMessages = [];
let lastMembers = [];
let searchTerm = '';

const portrait = (uid) => avatarUrl(uid);

function fmt(stamp) {
  if (!stamp) return '';
  return new Date(stamp).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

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
  const rows = mods
    .map((m) => `<li>${modIcon(m)}<span class="mod-title">${esc(m.title || m.slug)}</span><small>${esc(m.version || '')}</small></li>`)
    .join('');
  return `<div class="msg-card">
    <div class="msg-card-head"><b>${esc(payload.label || '整合包分享')}</b><span class="tag">${mods.length} 个组件</span></div>
    <div class="msg-card-body">
      <ul>${rows || '<li><span class="ph">·</span><span class="mod-title">空包</span></li>'}</ul>
      ${message.mine
        ? '<small class="muted-note">已发出</small>'
        : `<div class="msg-card-actions">
             <button class="small" data-import="${message.id}">加入我的草稿</button>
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
  return `<button class="msg-pin" data-pin="${message.id}" title="${pinned ? '取消置顶' : '置顶'}">${pinned ? '★' : '☆'}</button>`;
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
  return `blockatlas-chat-queue:${base()}`;
}

function loadQueue() {
  try {
    return JSON.parse(localStorage.getItem(queueKey()) || '[]');
  } catch {
    return [];
  }
}

function saveQueue(items) {
  try {
    localStorage.setItem(queueKey(), JSON.stringify(items));
  } catch {
    /* storage may be unavailable; the in-memory render still works */
  }
}

function pendingBubble(item) {
  const failed = item.status === 'failed';
  return `<div class="msg ${failed ? 'failed' : 'sending'}">
    <span class="queued-state">${failed ? '⚠ 发送失败' : '发送中…'}</span>
    <div class="queued-body">${highlight(item.body)}</div>
    <span class="queued-actions">
      ${failed ? `<button class="small ghost" data-retry="${item.id}">重试</button>` : ''}
      <button class="small ghost" data-drop-queue="${item.id}">丢弃</button>
    </span>
  </div>`;
}

function renderMessages() {
  if (!drawer || !active) return;
  const log = drawer.querySelector('#chat-log');
  const needle = searchTerm.trim().toLowerCase();
  const visible = lastMessages.filter(
    (message) => !needle || JSON.stringify(message).toLowerCase().includes(needle),
  );
  const ordered = [...visible].sort(
    (a, b) => Number(!!b.payload?.pinned) - Number(!!a.payload?.pinned),
  );
  log.innerHTML = ordered.length
    ? ordered.map(bubble).join('')
    : '<p class="hint">还没有消息。可以发一句话，或者从工作台分享一个整合包。</p>';
  const queued = loadQueue().filter((item) => item.base === base());
  if (queued.length) log.insertAdjacentHTML('beforeend', queued.map(pendingBubble).join(''));
  log.scrollTop = log.scrollHeight;
}

async function openGraphFromCard() {
  const { openConflictGraph } = await import('./conflicts.js');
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
      const result = await api(`${base()}/pack/${button.dataset.import}/import`, { method: 'POST' });
      button.disabled = true;
      button.textContent = '已加入草稿';
      toast(result.last || '已并入草稿');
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
      if (!item) return;
      saveQueue(loadQueue().map((q) => (q.id === id ? { ...q, status: 'sending' } : q)));
      renderMessages();
      try {
        await api(item.base, { method: 'POST', body: { body: item.body } });
        saveQueue(loadQueue().filter((q) => q.id !== id));
        await refresh();
      } catch (error) {
        saveQueue(loadQueue().map((q) => (q.id === id ? { ...q, status: 'failed' } : q)));
        renderMessages();
        toast(error.message);
      }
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
  drawer.setAttribute('aria-label', '聊天');
  drawer.innerHTML = `
    <header>
      <span class="chat-avatar" id="chat-avatar"></span>
      <span class="chat-who"><strong id="chat-name">好友</strong><small id="chat-sub">好友 · 消息仅彼此可见</small></span>
      <button class="chat-close" type="button" title="关闭">×</button>
    </header>
    <div class="chat-log" id="chat-log"></div>
    <div class="chat-tools">
      <button class="small ghost" type="button" data-share>分享整合包</button>
      <button class="small ghost" type="button" data-invite>邀请联机</button>
    </div>
    <div class="chat-search-row"><input class="chat-search" placeholder="搜索当前会话消息…" aria-label="搜索消息"></div>
    <div class="mention-picker" id="mention-picker" hidden></div>
    <form class="chat-invite-form" id="chat-invite-form" hidden>
      <input name="address" placeholder="服务器地址，例如 127.0.0.1:25565" maxlength="120" required>
      <input name="note" placeholder="备注（可选）" maxlength="200">
      <button class="small">发送邀请</button>
    </form>
    <form class="chat-compose" id="chat-compose">
      <input name="body" placeholder="说点什么… 输入 @ 可提及成员" maxlength="1000" autocomplete="off" required>
      <button>发送</button>
    </form>`;
  document.body.appendChild(drawer);
  drawer.querySelector('.chat-close').onclick = closeChat;
  drawer.querySelector('[data-share]').onclick = shareCurrent;
  drawer.querySelector('[data-invite]').onclick = () => {
    const form = drawer.querySelector('#chat-invite-form');
    form.hidden = !form.hidden;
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
  const data = await api(base());
  lastMessages = data.messages || [];
  lastMembers = collectMembers(data);
  renderMessages();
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
  searchTerm = '';
  lastMessages = [];
  lastMembers = [];
  if (drawer) {
    drawer.querySelector('.chat-search').value = '';
    drawer.querySelector('#mention-picker').hidden = true;
  }
}

export async function openChat(uid, nickname) {
  if (!uid) return;
  ensureDrawer();
  resetConversation();
  active = { kind: 'dm', id: Number(uid), title: nickname };
  paintHeader(`<img src="${esc(portrait(uid))}" alt="" width="36" height="36">`, nickname, '好友 · 消息仅彼此可见', `#player/${Number(uid)}`);
  drawer.classList.add('open');
  try {
    await refresh();
  } catch (error) {
    toast(error.message);
    return;
  }
  startPolling();
}

export async function openRoom(rid, name) {
  if (!rid) return;
  ensureDrawer();
  resetConversation();
  active = { kind: 'room', id: Number(rid), title: name };
  paintHeader(`<span class="chat-avatar-letter">${esc((name || '群').slice(0, 1))}</span>`, name, '群聊');
  drawer.classList.add('open');
  try {
    await refresh();
  } catch (error) {
    toast(error.message);
    return;
  }
  startPolling();
}

export function closeChat() {
  active = null;
  clearInterval(poller);
  poller = null;
  resetConversation();
  if (drawer) drawer.classList.remove('open');
}

async function sendText(event) {
  event.preventDefault();
  const input = event.target.body;
  const body = input.value.trim();
  if (!body) return;
  const item = { id: Date.now(), base: base(), body, status: 'sending' };
  saveQueue([...loadQueue().filter((q) => q.base !== item.base), item]);
  input.value = '';
  drawer.querySelector('#mention-picker').hidden = true;
  renderMessages();
  try {
    await api(item.base, { method: 'POST', body: { body } });
    saveQueue(loadQueue().filter((q) => q.id !== item.id));
    await refresh();
  } catch (error) {
    saveQueue(loadQueue().map((q) => (q.id === item.id ? { ...q, status: 'failed' } : q)));
    renderMessages();
    toast('发送失败，已保留；可点「重试」');
  }
}

async function sendInvite(event) {
  event.preventDefault();
  try {
    await api(`${base()}/invite`, {
      method: 'POST',
      body: { address: event.target.address.value.trim(), note: event.target.note.value.trim() },
    });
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
  const data = await api(`${base()}/pack/${mid}/compare`);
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
       <p class="hint">「${esc(data.label)}」与当前草稿对比：对方 ${data.theirs_count} 个组件，我的草稿 ${data.mine_count} 个。</p>
       <div class="diff-grid">
         <section class="diff-col"><h4>可补齐 · ${data.only_theirs.length}</h4>
           <ul class="diff-list">${missing.join('') || '<li class="diff-empty">没有缺的组件</li>'}</ul></section>
         <section class="diff-col"><h4>对方没有 · ${data.only_mine.length}</h4>
           <ul class="diff-list">${extra.join('') || '<li class="diff-empty">无</li>'}</ul></section>
       </div>
       ${versions.length ? `<section class="diff-col"><h4>版本不同 · ${versions.length}</h4><ul class="diff-list">${versions.join('')}</ul></section>` : ''}
       ${warns.length ? `<section class="diff-warn"><b>补齐后会有 ${warns.length} 处冲突</b><ul>${warns.join('')}</ul><small>可只勾选安全组件，或到冲突图里处理后再补。</small></section>` : ''}
       <div class="modal-actions">
         <button class="ghost" id="diff-close">取消</button>
         <button id="diff-fill" ${safe.length ? '' : 'disabled'}>补齐 ${safe.length} 个安全组件</button>
       </div>
     </div>`,
  );
  const modalEl = document.querySelector('#modal');
  modalEl.querySelector('#diff-close').onclick = () => modalEl.close();
  modalEl.querySelector('#diff-fill').onclick = async (event) => {
    try {
      const result = await api(`${base()}/pack/${mid}/fill`, {
        method: 'POST',
        body: { slugs: safe.map((m) => m.slug) },
      });
      modalEl.close();
      toast(result.last || '已补齐到草稿');
      await refresh();
    } catch (error) {
      event.currentTarget.disabled = true;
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

export async function sendConflictCard(payload) {
  const [friends, rooms] = await Promise.all([
    api('/friends').catch(() => []),
    api('/rooms').catch(() => []),
  ]);
  const accepted = (friends || []).filter((friend) => friend.status === 'accepted');
  const rows = [
    ...accepted.map(
      (friend) =>
        `<button class="small ghost" data-conflict-to="${friend.other_id}" data-nickname="${esc(friend.nickname)}">发给 ${esc(friend.nickname)}</button>`,
    ),
    ...(rooms || []).map(
      (room) =>
        `<button class="small ghost" data-conflict-room="${room.id}" data-room-name="${esc(room.name)}">发到群聊 ${esc(room.name)}</button>`,
    ),
  ];
  openModal(
    '发送冲突报告',
    rows.length
      ? `<p class="hint">把冲突项和处理建议发给好友；对方可以在聊天里直接「导入并预检」。</p>
         <div class="share-list">${rows.join('')}</div>`
      : '<p class="hint">还没有好友或群聊，先去「好友」页添加。</p>',
  );
  const modalEl = document.querySelector('#modal');
  modalEl.querySelectorAll('[data-conflict-to]').forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`/chat/${button.dataset.conflictTo}/conflict`, { method: 'POST', body: payload });
        modalEl.close();
        toast('冲突报告已发送');
        await openChat(button.dataset.conflictTo, button.dataset.nickname);
      } catch (error) {
        toast(error.message);
      }
    };
  });
  modalEl.querySelectorAll('[data-conflict-room]').forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`/rooms/${button.dataset.conflictRoom}/conflict`, { method: 'POST', body: payload });
        modalEl.close();
        toast('冲突报告已发到群聊');
        await openRoom(button.dataset.conflictRoom, button.dataset.roomName);
      } catch (error) {
        toast(error.message);
      }
    };
  });
}

export async function openSharePackTo() {
  const friends = (await api('/friends')).filter((f) => f.status === 'accepted');
  const groups = await api('/rooms').catch(() => []);
  const rows = [
    ...friends.map((f) => `<button class="small ghost" data-share-to="${f.other_id}">发给 ${esc(f.nickname)}</button>`),
    ...groups.map((g) => `<button class="small ghost" data-share-room="${g.id}">发到群聊 ${esc(g.name)}</button>`),
  ];
  openModal(
    '分享整合包',
    rows.length
      ? `<p class="hint">把当前草稿的组件清单发出去，对方点一下就能并入自己的草稿。</p>
         <div class="share-list">${rows.join('')}</div>`
      : '<p class="hint">还没有好友或群聊，先去「好友」页添加。</p>',
  );
  document.querySelectorAll('[data-share-to]').forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`/chat/${button.dataset.shareTo}/pack`, { method: 'POST' });
        toast('已发送');
        document.querySelector('#modal').close();
      } catch (error) {
        toast(error.message);
      }
    };
  });
  document.querySelectorAll('[data-share-room]').forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`/rooms/${button.dataset.shareRoom}/pack`, { method: 'POST' });
        toast('已发到群聊');
        document.querySelector('#modal').close();
      } catch (error) {
        toast(error.message);
      }
    };
  });
}

export async function openCreateRoom(onCreated) {
  const friends = (await api('/friends')).filter((f) => f.status === 'accepted');
  openModal(
    '创建群聊',
    `<p class="hint">群聊至少需要一位好友。之后群主还可以继续加人。</p>
     <form id="room-form">
       <label for="room-name">群聊名称</label>
       <input id="room-name" name="name" required maxlength="30" placeholder="比如：周末生存小队">
       <div class="room-members">${
         friends.length
           ? friends
               .map(
                 (f) => `<label class="room-pick"><input type="checkbox" name="member" value="${f.other_id}"> ${esc(f.nickname)}</label>`,
               )
               .join('')
           : '<p class="hint">还没有好友可以邀请。</p>'
       }</div>
       <button>创建</button>
     </form>`,
  );
  document.querySelector('#room-form').onsubmit = async (event) => {
    event.preventDefault();
    const form = event.target;
    const members = form.querySelectorAll('input[name="member"]:checked');
    if (!members.length) {
      toast('至少选一位好友');
      return;
    }
    try {
      const room = await api('/rooms', {
        method: 'POST',
        body: { name: form.name.value.trim(), members: [...members].map((m) => Number(m.value)) },
      });
      document.querySelector('#modal').close();
      toast('群聊已创建');
      await openRoom(room.id, room.name);
      onCreated?.();
    } catch (error) {
      toast(error.message);
    }
  };
}
