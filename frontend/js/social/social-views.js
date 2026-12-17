import { $, api, esc, state, toast } from '../app/player-client.js';
import { item } from '../shared/items.js';
import { openChat, openRoom, openCreateRoom } from '../chat/chat.js';
import { avatarUrl, userProfileMeta } from '../shared/avatars.js';

export function createSocialViews({ query, navigate, landing, confirmAction, card, bindPosts, pager, bindPager, head }) {
  const relationLabels = {
    none: '申请好友',
    outgoing: '已申请 · 等待确认',
    incoming: '接受好友申请',
    accepted: '已是好友',
    self: '这是你自己',
  };
  function socialBack(fallback) {
    const b = $('#social-back');
    b.onclick = () => {
      if (history.state?.atlasFrom) history.back();
      else navigate(fallback);
    };
  }
  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[href^="#player/"],a[href^="#post/"]');
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.defaultPrevented) return;
    e.preventDefault();
    if (location.hash === link.hash) return;
    history.pushState({ atlasFrom: state.view, filters: state.filters }, '', link.hash);
    navigate(landing(), false);
  });
  async function refreshPlayerPosts() {
    const stream = $('.journal-stream'),
      page = state.page;
    const posts = await api('/posts?author_id=' + state.entity + '&page=' + page);
    if (!stream?.isConnected || state.page !== page) return;
    const lastPage = Math.max(1, Math.ceil(posts.total / 12));
    if (page > lastPage) {
      state.page = lastPage;
      return refreshPlayerPosts();
    }
    state.posts = posts.items;
    $('.journal-bar small').textContent = posts.total;
    stream.innerHTML =
      posts.items.map((x) => card(x)).join('') || '<p class="empty">暂时没有可查看的动态。</p>';
    stream.parentElement.querySelector('.pagination')?.remove();
    if (posts.total > 12) {
      stream.insertAdjacentHTML('afterend', pager(posts.total));
      bindPager();
    }
    bindPosts();
  }
  async function playerView() {
    const target = $('#content'),
      uid = state.entity;
    const [p, posts] = await Promise.all([
      api('/players/' + uid),
      api('/posts?author_id=' + uid + '&page=' + state.page),
    ]);
    if (!target.isConnected) return;
    state.posts = posts.items;
    const canAct = p.relationship === 'none' || p.relationship === 'incoming';
    const meta = userProfileMeta(uid);
    const subParts = [
      `@${esc(p.username)}`,
      meta?.mc_id ? `MC: ${esc(meta.mc_id)}` : '',
      meta?.playstyle ? `# ${esc(meta.playstyle)}` : '',
    ]
      .filter(Boolean)
      .join(' · ');
    target.innerHTML = `<button class="identity-back small ghost" id="social-back">返回</button><header class="player-banner"><img src="${esc(avatarUrl(uid))}" alt=""><div><h1>${esc(p.nickname)}</h1><small>${subParts}</small>${meta?.bio ? `<p class="player-bio-line">${esc(meta.bio)}</p>` : ''}</div>${canAct ? `<button id="player-request">${relationLabels[p.relationship]}</button>` : `<span class="relationship">${relationLabels[p.relationship]}</span>`}</header>
      <div class="journal-bar"><h2>${item('draft')}发布的动态 <small>${posts.total}</small></h2></div><div class="journal-stream">${posts.items.map((x) => card(x)).join('') || '<p class="empty">暂时没有可查看的动态。</p>'}</div>${posts.total > 12 ? pager(posts.total) : ''}`;
    socialBack('feed');
    bindPosts();
    if (posts.total > 12) bindPager();
    const enableMessage = () => {
      const relation = target.querySelector('.relationship');
      if (!relation) return;
      const message = document.createElement('button');
      message.type = 'button';
      message.className = 'small';
      message.innerHTML = item('chat') + '发消息';
      message.onclick = () => openChat(uid, p.nickname);
      const label = document.createElement('span');
      label.textContent = relation.textContent;
      relation.replaceChildren(label, message);
    };
    if (p.relationship === 'accepted') enableMessage();
    if (canAct)
      $('#player-request').onclick = async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        try {
          const incoming = p.relationship === 'incoming';
          await api(incoming ? '/friends/' + p.friend_id : '/friends', {
            method: incoming ? 'PUT' : 'POST',
            body: incoming ? { action: 'accept' } : { user_id: uid },
          });
          toast(incoming ? '已成为好友' : '好友申请已发送');
          if (!target.isConnected) return;
          btn.outerHTML = `<span class="relationship">${incoming ? relationLabels.accepted : relationLabels.outgoing}</span>`;
          if (incoming) {
            enableMessage();
            await refreshPlayerPosts();
          } // acceptance changes which posts are visible
        } catch (err) {
          btn.disabled = false;
          toast(err.message);
        }
      };
  }
  async function singlePost() {
    const target = $('#content'),
      id = state.entity;
    const p = await api('/posts/' + id);
    if (!target.isConnected) return;
    state.posts = [p];
    target.innerHTML = `<div class="story-detail"><button class="identity-back small ghost" id="social-back">返回</button><h1>${item('mine', 24)}帖子详情</h1>${card(p, true)}
      <section class="panel" id="story-comments"></section></div>`;
    socialBack('feed');
    bindPosts();
    if (p.user_id !== state.user.id && !p.hidden) {
      const counter = target.querySelector('.post-heat span');
      api('/posts/' + id + '/view', { method: 'POST' })
        .then(({ views }) => { counter.textContent = views; })
        .catch(() => {}); // A failed counter must not block reading.
    }
  }
  async function friendsView() {
    const host = $('#friends-body');
    let [list, rooms, threads] = await Promise.all([
      api('/friends'),
      api('/rooms').catch(() => []),
      api('/chat/threads').catch(() => []),
    ]);
    if (!host.isConnected) return;
    const unreadByUid = Object.fromEntries((threads || []).map((t) => [t.user.id, t.unread]));
    host.innerHTML = `<div id="room-panels"></div><div class="split friend-columns">
        <section class="panel friend-directory">
          <div class="directory-head">
            <h3>${item('friends')}通讯录</h3>
            <input type="search" id="friend-filter" aria-label="筛选通讯录" placeholder="筛选好友与申请">
          </div>
          <div id="friend-list"></div>
        </section>
        <div class="panel"><h3>${item('vision')}添加好友</h3>
          <form id="find-friend" class="filter"><input name="q" type="search" required maxlength="40" placeholder="输入昵称或用户名" aria-label="搜索好友"><button>搜索</button></form>
          <div id="friend-results" aria-live="polite"></div></div></div>`;
    const roomPanel = $('#room-panels'),
      friendList = $('#friend-list');
    function drawRooms() {
      roomPanel.innerHTML = rooms.length
        ? `<section class="panel"><h3>${item('chat')}群聊 · ${rooms.length}</h3><div class="room-list">${rooms
            .map(
              (r) =>
                `<button class="room-chip" data-room="${r.id}" data-name="${esc(r.name)}">${esc(r.name)}<small>${r.members.length} 人${r.unread ? ` · ${r.unread} 条未读` : ''}</small></button>`,
            )
            .join('')}</div></section>`
        : '';
      roomPanel
        .querySelectorAll('[data-room]')
        .forEach((b) => (b.onclick = () => openRoom(b.dataset.room, b.dataset.name)));
    }
    drawRooms();
    $('#new-room').disabled = false;
    $('#new-room').onclick = () =>
      openCreateRoom(async () => {
        try {
          rooms = await api('/rooms');
          if (host.isConnected) drawRooms();
        } catch (error) {
          toast(error.message);
        }
      });
    async function refreshFriends() {
      list = await api('/friends');
      if (!host.isConnected) return;
      drawFriends();
      bindResults();
    }
    const filter = $('#friend-filter');
    function drawFriends() {
      const query = filter.value.trim().toLowerCase();
      const groups = new Map([
        ['好友申请', []],
        ['我的好友', []],
        ['已发申请', []],
      ]);
      for (const f of list) {
        if (query && ![f.nickname, f.username].some((name) => name.toLowerCase().includes(query))) continue;
        const group =
          f.status === 'accepted' ? '我的好友' : f.receiver === state.user.id ? '好友申请' : '已发申请';
        groups.get(group).push(f);
      }
      const row = (f) =>
        `<div class="friend"><a class="friend-avatar-link" href="#player/${f.other_id}" aria-label="查看${esc(f.nickname)}的主页"><img class="avatar avatar-pic" src="${esc(avatarUrl(f.other_id))}" alt=""></a><div class="info"><a class="author-link" href="#player/${f.other_id}"><strong>${esc(f.nickname)}</strong></a><small>@${esc(f.username)} · ${f.status === 'accepted' ? '已成为好友' : f.requester === state.user.id ? '等待对方确认' : '请求添加你为好友'}</small></div>${f.status === 'pending' && f.receiver === state.user.id ? `<button class="small" data-accept="${f.id}">接受</button>` : ''}${f.status === 'accepted' ? `<button class="small" data-chat="${f.other_id}" data-nickname="${esc(f.nickname)}">${item('chat', 16)}聊天${unreadByUid[f.other_id] ? `<span class="unread-dot">${unreadByUid[f.other_id]}</span>` : ''}</button>` : ''}<button class="small ghost" data-remove-friend="${f.id}">${f.status === 'accepted' ? '移除' : f.receiver === state.user.id ? '拒绝' : '取消'}</button></div>`;
      friendList.innerHTML =
        [...groups]
          .filter(([, items]) => items.length)
          .map(([title, items]) => `<h4>${title} <small>${items.length}</small></h4>${items.map(row).join('')}`)
          .join('') ||
        `<p class="muted">${query ? '没有匹配的联系人。' : '还没有好友，可以通过昵称或用户名添加。'}</p>`;
      friendList.querySelectorAll('[data-accept]').forEach(
        (b) =>
          (b.onclick = async () => {
            try {
              await api('/friends/' + b.dataset.accept, {
                method: 'PUT',
                body: { action: 'accept' },
              });
              await refreshFriends();
              toast('已成为好友');
            } catch (e) {
              toast(e.message);
            }
          }),
      );
      friendList.querySelectorAll('[data-remove-friend]').forEach(
        (b) =>
          (b.onclick = () =>
            confirmAction('移除关系', '取消申请或移除好友后，可以重新发起申请。', async () => {
              await api('/friends/' + b.dataset.removeFriend, {
                method: 'DELETE',
              });
              await refreshFriends();
            })),
      );
      friendList
        .querySelectorAll('[data-chat]')
        .forEach((b) => (b.onclick = () => openChat(b.dataset.chat, b.dataset.nickname)));
    }
    filter.oninput = drawFriends;
    drawFriends();
    let searchVersion = 0;
    $('#find-friend').onsubmit = async (event) => {
      event.preventDefault();
      const request = ++searchVersion;
      $('#friend-results').textContent = '正在搜索…';
      try {
        const result = await api('/users/search?' + new URLSearchParams(new FormData(event.target)));
        if (!host.isConnected || request !== searchVersion) return;
        $('#friend-results').innerHTML = result.length
          ? result
              .map(
                (u) =>
                  `<div class="friend"><a class="friend-avatar-link" href="#player/${u.id}" aria-label="查看${esc(u.nickname)}的主页"><img class="avatar avatar-pic" src="${esc(avatarUrl(u.id))}" alt=""></a><div class="info"><a class="author-link" href="#player/${u.id}"><strong>${esc(u.nickname)}</strong></a><small>@${esc(u.username)}</small></div><button class="small" data-add-friend="${u.id}">添加好友</button></div>`,
              )
              .join('')
          : '<p class="muted">没有找到匹配的用户</p>';
        bindResults();
      } catch (e) {
        if (host.isConnected && request === searchVersion) $('#friend-results').textContent = e.message;
      }
    };
    function bindResults() {
      host.querySelectorAll('[data-add-friend]').forEach((b) => {
        b.disabled = false;
        b.textContent = '添加好友';
        b.onclick = null;
        const relation = list.find((f) => f.other_id === Number(b.dataset.addFriend));
        if (relation) {
          b.disabled = true;
          b.textContent =
            relation.status === 'accepted'
              ? '已是好友'
              : relation.requester === state.user.id
                ? '已申请'
                : '待接受';
          return;
        }
        b.onclick = async () => {
          try {
            await api('/friends', {
              method: 'POST',
              body: { user_id: Number(b.dataset.addFriend) },
            });
            toast('申请已发送');
            await refreshFriends();
          } catch (e) {
            toast(e.message);
          }
        };
      });
    }
  }

  return { playerView, singlePost, friendsView, refreshPlayerPosts };
}
