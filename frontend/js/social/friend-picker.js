import { api, esc, state, toast } from '../app/player-client.js';
import { avatarUrl } from '../shared/avatars.js';
import { item } from '../shared/items.js';

const ROOM_INVITE_LIMIT = 20;
const MESSAGE_LIMIT = 65536;

function contactRow(friend, sharing) {
  const id = Number(friend.other_id);
  const name = friend.nickname || friend.username;
  return `<label class="fp-row">
    <img src="${esc(avatarUrl(id))}" width="32" height="32" alt="" loading="lazy">
    <span><b>${esc(name)}</b>${friend.username ? `<small>@${esc(friend.username)}</small>` : ''}</span>
    <small data-sent hidden>已发送</small>
    <input type="checkbox" name="member" value="${id}" ${sharing ? `data-share-to="${id}"` : ''}>
  </label>`;
}

function replyPreview() {
  return `<section class="fp-preview">
    <div class="fp-bar">
      <label for="fp-text">分享内容</label>
      <button type="button" class="ghost small" data-revert hidden>恢复原文</button>
      <button type="button" class="ghost small" data-edit>编辑</button>
    </div>
    <textarea id="fp-text" readonly maxlength="${MESSAGE_LIMIT}"></textarea>
    <div class="fp-bar"><small>编辑仅影响本次分享</small><small data-length></small></div>
  </section>`;
}

export async function openFriendPicker({ reply, onSent, onCreated }) {
  const sharing = reply !== undefined;
  const id = sharing ? 'share-reply' : 'create-room';
  const uid = state.user?.id;
  if (!uid || document.getElementById(id)?.open) return;
  const contacts = (await api('/friends')).filter(f => f.status === 'accepted');
  if (state.user?.id !== uid || document.getElementById(id)?.open) return;

  // The post editor can already own #modal when sharing from the assistant.
  const dialog = document.createElement('dialog');
  dialog.id = id;
  dialog.className = 'friend-picker';
  dialog.setAttribute('aria-labelledby', id + '-title');
  dialog.innerHTML = `<div class="modal-head">
      <h2 id="${id}-title">${item('friends', 24)}${sharing ? '分享回复给好友' : '创建群聊'}</h2>
      <button type="button" class="ghost small" data-close aria-label="关闭">×</button>
    </div>
    <form id="${sharing ? 'reply-form' : 'room-form'}">
      <div class="fp-content">
        ${sharing ? replyPreview() : `<label class="fp-name">群聊名称
          <input id="room-name" required maxlength="30" placeholder="比如：周末生存小队">
        </label>`}
        <section class="fp-contacts">
          <div class="fp-bar"><label for="fp-search">选择好友</label><small data-count aria-live="polite"></small></div>
          <input id="fp-search" type="search" placeholder="搜索昵称或用户名" autocomplete="off">
          <div class="fp-list">
            ${contacts.map(f => contactRow(f, sharing)).join('')}
            <p class="hint" data-empty>${contacts.length ? '没有匹配的好友' : '还没有好友，请先添加好友。'}</p>
          </div>
        </section>
      </div>
      <div class="fp-actions">
        <span role="alert"></span>
        <button type="submit">${sharing ? '发送' : '创建群聊'}</button>
      </div>
    </form>`;

  const find = selector => dialog.querySelector(selector);
  const form = find('form');
  const submit = find('[type=submit]');
  const search = find('#fp-search');
  const text = find('#fp-text');
  const roomName = find('#room-name');
  const error = find('[role=alert]');
  const members = [...form.querySelectorAll('[name=member]')];
  const selected = () => members.filter(m => m.checked);
  let busy = false;

  function update() {
    const count = selected().length;
    find('[data-count]').textContent = `已选 ${count}${sharing ? '' : ' / ' + ROOM_INVITE_LIMIT} 人`;
    if (sharing) {
      find('[data-length]').textContent = text.value.length.toLocaleString() + ' 字';
      find('[data-revert]').hidden = text.value === reply;
    }
    for (const member of members) {
      member.disabled = member.closest('label').hasAttribute('data-delivered')
        || (!sharing && !member.checked && count >= ROOM_INVITE_LIMIT);
    }
    submit.disabled = busy || !count || (sharing
      ? !text.value.trim() || text.value.length > MESSAGE_LIMIT
      : !roomName.value.trim());
    submit.textContent = busy ? (sharing ? '发送中…' : '创建中…')
      : sharing ? (count ? `发送给 ${count} 人` : '发送') : '创建群聊';
  }

  function filter() {
    const keyword = search.value.trim().toLowerCase();
    let visible = 0;
    members.forEach(member => {
      const row = member.closest('label');
      row.hidden = !row.querySelector('span').textContent.toLowerCase().includes(keyword);
      if (!row.hidden) visible++;
    });
    find('[data-empty]').hidden = visible > 0;
  }

  if (sharing) {
    text.value = reply;
    find('[data-edit]').onclick = event => {
      text.readOnly = !text.readOnly;
      event.currentTarget.textContent = text.readOnly ? '编辑' : '完成';
      if (!text.readOnly) text.focus();
    };
    find('[data-revert]').onclick = () => {
      text.value = reply;
      update();
    };
  }
  search.oninput = filter;
  search.onkeydown = event => {
    if (event.key === 'Enter') event.preventDefault();
  };
  form.oninput = update;
  find('[data-close]').onclick = () => dialog.close();
  dialog.oncancel = event => { if (busy) event.preventDefault(); };
  dialog.onclose = () => dialog.remove();

  async function share(recipients, body) {
    const failures = [];
    for (const member of recipients) {
      if (state.user?.id !== uid) return dialog.close();
      try {
        await api('/chat/' + member.value, {method: 'POST', body: {body}});
      } catch (err) {
        failures.push(err.message);
        continue;
      }
      // Keep successful recipients out of retries, including those hidden by search.
      member.checked = false;
      const row = member.closest('label');
      row.setAttribute('data-delivered', '');
      row.querySelector('[data-sent]').hidden = false;
      onSent(member.value);
      update();
    }
    if (failures.length) {
      search.value = '';
      filter();
      error.textContent = `${failures.length} 人发送失败，已保留勾选。${failures[0]}`;
    } else {
      dialog.close();
      toast(`已发送给 ${recipients.length} 位好友`);
    }
  }

  form.onsubmit = async event => {
    event.preventDefault();
    if (busy || submit.disabled) return;
    if (state.user?.id !== uid) return dialog.close();
    const recipients = selected();
    busy = true;
    form.inert = true;
    find('[data-close]').disabled = true;
    error.textContent = '';
    update();
    try {
      if (sharing) {
        await share(recipients, text.value.trim());
      } else {
        const room = await api('/rooms', {method: 'POST', body: {
          name: roomName.value.trim(), members: recipients.map(m => Number(m.value)),
        }});
        dialog.close();
        toast('群聊已创建');
        await onCreated(room);
      }
    } catch (err) {
      if (dialog.open) error.textContent = err.message;
      else toast(err.message);
    } finally {
      busy = false;
      form.inert = false;
      find('[data-close]').disabled = false;
      update();
    }
  };
  filter();
  update();
  (document.fullscreenElement || document.body).append(dialog);
  dialog.showModal();
  (sharing ? search : roomName).focus();
}
