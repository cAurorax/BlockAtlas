import {item as sprite} from '../shared/items.js';
let pollTimer = null;

export function mountNotificationCenter({ api, esc, toast, navigate, openChat, openRoom }) {
  const hudHost = document.querySelector('.hud-notif-slot');
  const main = document.querySelector('#app > main');
  const mountTarget = hudHost || main;
  if (!mountTarget) return;

  let dock = mountTarget.querySelector('#notif-dock');
  if (!dock) {
    dock = document.createElement('div');
    dock.id = 'notif-dock';
    dock.className = 'notif-dock';
    dock.innerHTML = `
      <button type="button" id="notif-bell" class="notif-bell" aria-label="通知中心" aria-expanded="false" aria-controls="notif-panel" title="通知中心">
        <span class="notif-ico" aria-hidden="true">${sprite('notice',20)}</span>
        <span class="notif-label">消息</span>
        <span class="notif-badge" id="notif-badge" hidden>0</span>
      </button>
      <section class="notif-panel" id="notif-panel" hidden aria-label="通知中心">
        <header class="notif-head">
          <strong>消息与动态</strong>
          <button type="button" class="small ghost" id="notif-read-all">全部已读</button>
        </header>
        <div class="notif-tabs" role="tablist">
          <button type="button" role="tab" aria-controls="notif-list" data-notif-tab="all" aria-selected="true">全部</button>
          <button type="button" role="tab" aria-controls="notif-list" data-notif-tab="social" aria-selected="false">社交协作</button>
          <button type="button" role="tab" aria-controls="notif-list" data-notif-tab="activity" aria-selected="false">帖子互动</button>
        </div>
        <div class="notif-list" id="notif-list" role="tabpanel" aria-label="消息列表">
          <p class="hint">正在加载通知…</p>
        </div>
      </section>`;
    mountTarget.prepend(dock);
  }

  let activeTab = 'all';
  let latestData = { unread_count: 0, items: [] };

  const bell = dock.querySelector('#notif-bell');
  const badge = dock.querySelector('#notif-badge');
  const panel = dock.querySelector('#notif-panel');
  const listEl = dock.querySelector('#notif-list');
  const readAllBtn = dock.querySelector('#notif-read-all');

  function fmtTime(val) {
    if (!val) return '';
    try {
      return new Date(val).toLocaleString('zh-CN', {
        timeZone: 'Asia/Shanghai',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return '';
    }
  }

  function paintList() {
    const unread = Number(latestData.unread_count || 0);
    badge.hidden = unread <= 0;
    badge.textContent = unread > 99 ? '99+' : String(unread);
    bell.classList.toggle('has-unread', unread > 0);
    bell.setAttribute('aria-label',unread?'通知中心，'+unread+' 条未读':'通知中心');

    const rows = (latestData.items || []).filter(
      (item) => activeTab === 'all' || item.category === activeTab,
    );
    const key=JSON.stringify([activeTab,rows]);
    if(listEl.rendered===key)return;
    listEl.rendered=key;
    if (!rows.length) {
      listEl.innerHTML = '<div class="notif-empty">暂时没有相关消息</div>';
      return;
    }

    const icons = {
      friend_request: 'friends',
      invite: 'coop',
      dm: 'chat',
      room: 'friends',
      comment: 'chat',
      trial: 'java',
    };
    listEl.innerHTML = rows
      .map(
        (item, idx) => `<button type="button" class="notif-item ${item.unread ? 'unread' : ''}" data-notif-idx="${idx}">
          <span class="notif-item-ico">${sprite(icons[item.kind]||'notice')}</span>
          <span class="notif-item-body">
            <b>${esc(item.title)}</b>
            ${item.body ? `<small>${esc(item.body)}</small>` : ''}
            <time>${esc(fmtTime(item.created_at))}</time>
          </span>
        </button>`,
      )
      .join('');

    listEl.querySelectorAll('[data-notif-idx]').forEach((btn) => {
      btn.onclick = async () => {
        const item = rows[Number(btn.dataset.notifIdx)];
        if (!item) return;
        panel.hidden = true;
        bell.setAttribute('aria-expanded', 'false');
        const act = item.action || {};
        if (act.view === 'post' && act.post_id) {
          location.hash = `post/${act.post_id}`;
          return;
        }
        if (act.view === 'friends') {
          await navigate('friends');
          if (act.chat_uid && openChat) {
            openChat(act.chat_uid, act.chat_name || '好友').catch(() => {});
          } else if (act.room_id && openRoom) {
            openRoom(act.room_id).catch(() => {});
          }
          return;
        }
        if (act.view) {
          await navigate(act.view);
        }
      };
    });
  }

  let generation=0;
  async function refresh() {
    if (!dock.isConnected) {
      clearInterval(pollTimer);
      pollTimer = null;
      return;
    }
    try {
      const version=++generation;
      const data = await api('/notifications');
      if (!dock.isConnected || version!==generation)return;
      latestData=data;
      paintList();
    } catch {
      /* ignore background poll failure */
    }
  }

  bell.onclick = async (e) => {
    e.stopPropagation();
    const nextOpen = panel.hidden;
    panel.hidden = !nextOpen;
    bell.setAttribute('aria-expanded', String(nextOpen));
    if (nextOpen) await refresh();
  };

  const tabs=[...dock.querySelectorAll('[data-notif-tab]')];
  tabs.forEach((tab,i) => {
    tab.tabIndex=i===0?0:-1;
    tab.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
      e.preventDefault();
      const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(i+(e.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length;
      tabs[next].focus();
      tabs[next].click();
    };
    tab.onclick = () => {
      activeTab = tab.dataset.notifTab;
      dock.querySelectorAll('[data-notif-tab]').forEach((el) => {
        el.setAttribute('aria-selected', String(el.dataset.notifTab === activeTab));
        el.tabIndex=el.dataset.notifTab===activeTab?0:-1;
      });
      paintList();
    };
  });

  readAllBtn.onclick = async () => {
    readAllBtn.disabled = true;
    try {
      await api('/notifications/read-all', { method: 'POST' });
      await refresh();
      toast('已将互动提醒标为已读');
    } catch (err) {
      toast(err.message);
    } finally {
      readAllBtn.disabled = false;
    }
  };

  if (!window.__atlasNotifBound) {
    window.__atlasNotifBound = true;
    document.addEventListener('keydown',event=>{
      const panel=document.querySelector('#notif-panel:not([hidden])');
      if(event.key!=='Escape'||!panel||document.querySelector('dialog[open]'))return;
      event.preventDefault();
      panel.hidden=true;
      const trigger=document.querySelector('#notif-bell');
      trigger.setAttribute('aria-expanded','false');
      trigger.focus();
    });
    document.addEventListener('click', (event) => {
      const currentDock = document.querySelector('#notif-dock');
      if (!currentDock) return;
      const p = currentDock.querySelector('#notif-panel');
      const b = currentDock.querySelector('#notif-bell');
      if (p && !p.hidden && !currentDock.contains(event.target)) {
        p.hidden = true;
        b?.setAttribute('aria-expanded', 'false');
      }
    });
  }

  clearInterval(pollTimer);
  pollTimer = setInterval(refresh, 25000);
  refresh();
}
