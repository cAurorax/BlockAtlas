import {avatarUrl} from '../shared/avatars.js';
import {item} from '../shared/items.js';
import {commentReportButton, reportComment} from './post-reports.js';

// A feed can have more than one discussion open. Keep each draft, reply target
// and cursor attached to its own card; never replace the post or its video.
export function bindComments(context) {
  for (const pill of document.querySelectorAll('[data-comments]')) {
    const post = context.state.posts.find(p => p.id === Number(pill.dataset.comments));
    if (!post || pill.onclick) continue;
    const detail = pill.closest('.story-detail')?.querySelector('#story-comments');
    const host = detail || document.createElement('section');
    if (!detail) {
      host.id = 'discussion-' + post.id;
      host.hidden = true;
    }
    host.classList.add('discussion');
    pill.setAttribute('aria-label', '评论 ' + post.comment_count);
    pill.setAttribute('aria-expanded', String(!host.hidden));
    if (detail) mount(host, pill, post, true, context);
    else pill.onclick = () => {
      pill.closest('.journal-card').append(host);
      mount(host, pill, post, false, context);
    };
  }
}

function mount(host, pill, post, detail, {api, state, date, esc, toast}) {
  const batch = detail ? 5 : 3;
  const url = '/posts/' + post.id;
  let floors = {items: [], remaining: 0};
  let reply = null, busy = false, collapsed = false;

  pill.setAttribute('aria-controls', host.id);
  host.innerHTML = `<div class="discussion-heading">
      <h2>${item('chat', 19)}评论 <small>${post.comment_count}</small></h2>
      <button type="button" data-fold>收起全部</button>
    </div>
    <div class="discussion-list" aria-live="polite"></div>
    <form class="comment-form" ${post.hidden ? 'hidden' : ''}>
      <div class="reply-indicator" hidden><span></span><button type="button" data-abandon>取消回复</button></div>
      <textarea class="comment-content" aria-label="写评论" maxlength="500" rows="1" required placeholder="写评论…"></textarea>
      <button type="submit">发送</button>
    </form>`;
  const list = host.querySelector('.discussion-list');
  const form = host.querySelector('.comment-form');
  const input = form.querySelector('textarea');
  const heading = host.querySelector('.discussion-heading button');
  const row = (comment, root) => {
    const {id, user_id, nickname, content, created_at, reply_to} = comment;
    const mine = user_id === state.user.id;
    const owner = user_id === post.user_id;
    const canDelete = mine || post.user_id === state.user.id || state.user.role === 'admin';
    return `<div class="comment-row" data-comment="${id}">
      <a href="#player/${user_id}" tabindex="-1" aria-hidden="true"><img loading="lazy" src="${esc(avatarUrl(user_id))}" alt=""></a>
      <div class="comment-copy">
        <div class="comment-meta"><a href="#player/${user_id}">${esc(nickname)}</a>
          ${owner ? '<span>楼主</span>' : ''}${!root && detail ? `<small>${comment.floor} 楼</small>` : ''}</div>
        <p>${root && comment.parent_id !== root.id ? `<span class="reply-name">回复 ${esc(reply_to)}：</span>` : ''}${esc(content)}</p>
        <div class="comment-actions">
          <time>${date(created_at)}</time>
          ${!post.hidden ? `<button type="button" data-like="${id}" aria-pressed="${!!comment.liked}">${likeLabel(comment)}</button>
          <button type="button" data-reply="${id}">回复</button>` : ''}
          ${!mine && !post.hidden ? commentReportButton(comment) : ''}
          ${canDelete ? `<button type="button" data-delete-comment="${id}">删除</button>` : ''}
        </div>
      </div>
    </div>`;
  };
  function likeLabel(comment) {
    return `${item('star', 14)}${comment.liked ? '已赞' : '赞'}${comment.likes ? ' ' + comment.likes : ''}`;
  }
  // A reaction never locks the reply draft, changes submit state or repaints the list.
  const liking = new Set();
  async function toggleLike(comment) {
    const {id} = comment;
    if (liking.has(id)) return;
    liking.add(id);
    try {
      const data = await api('/comments/' + id + '/like', {method:'PUT', body:{enabled: !comment.liked}});
      const current = floors.items.flatMap(f => [f, ...f.replies.items]).find(c => c.id === id);
      if (!current) return;
      Object.assign(current, data);
      const button = list.querySelector(`[data-like="${id}"]`);
      if (button) {
        button.innerHTML = likeLabel(current);
        button.setAttribute('aria-pressed', String(data.liked));
      }
    } catch (e) {
      if (host.isConnected) toast(e.message);
    } finally {
      liking.delete(id);
    }
  }
  function thread(floor) {
    const {items, remaining} = floor.replies;
    if (!items.length && !remaining) return '';
    return `<div class="comment-replies">${items.map(c => row(c, floor)).join('')}
      <div class="comment-pages">
        ${remaining ? `<button type="button" data-more="${floor.id}">展开${items.length ? '更多' : ''}回复（${remaining}）</button>` : ''}
        ${items.length ? `<button type="button" data-fold-thread="${floor.id}">收起回复</button>` : ''}
      </div></div>`;
  }
  function render() {
    heading.textContent = collapsed ? '展开评论' : '收起全部';
    heading.hidden = detail && !floors.items.length && !floors.remaining;
    list.hidden = collapsed;
    list.innerHTML = collapsed ? '' : floors.items.map(f =>
      `<section class="comment-floor" data-floor="${f.id}">${row(f)}${thread(f)}</section>`
    ).join('') + `<div class="comment-pages">
      ${floors.remaining ? `<button type="button" data-more="0">展开更多评论（${floors.remaining}）</button>` : ''}
      ${floors.items.length >= batch ? '<button type="button" data-fold>收起全部</button>' : ''}
    </div>`;
    if (!collapsed && !floors.items.length && !floors.remaining)
      list.innerHTML = '<p class="muted">还没有评论</p>';
  }
  function totals(data) {
    post.comment_count = data.total;
    pill.innerHTML = item('chat', 17) + ' ' + data.total;
    pill.setAttribute('aria-label', '评论 ' + data.total);
    host.querySelector('h2 small').textContent = data.total;
  }
  function target(comment = null, floor = null) {
    reply = comment && {comment, floor};
    const label = form.querySelector('.reply-indicator');
    label.hidden = !reply;
    label.querySelector('span').textContent = reply ? '回复 ' + comment.nickname : '';
    input.placeholder = reply ? '写回复…' : '写评论…';
  }
  async function run(action) {
    if (busy) return;
    busy = true;
    host.setAttribute('aria-busy', 'true');
    form.querySelector('[type=submit]').disabled = true;
    try { await action(); }
    catch (e) {
      if (!host.isConnected) return;
      toast(e.message);
    } finally {
      busy = false;
      host.removeAttribute('aria-busy');
      form.querySelector('[type=submit]').disabled = false;
    }
  }
  async function load(floor = null, reset = false) {
    const group = floor ? floor.replies : floors;
    const params = new URLSearchParams({limit: batch});
    if (floor) params.set('root', floor.id);
    if (!reset && group.items.length) params.set('before', group.items.at(-1).id);
    let data;
    try {
      data = await api(url + '/discussion?' + params);
    } catch (error) {
      if (!floor && !group.items.length)
        list.innerHTML = '<button type="button" data-more="0">重新加载评论</button>';
      throw error;
    }
    if (!host.isConnected) return;
    group.items = reset ? data.items : group.items.concat(data.items);
    group.remaining = data.remaining;
    totals(data);
    render();
  }
  function toggle() {
    if (busy) return;
    const opening = host.hidden || collapsed;
    collapsed = !opening;
    if (!detail) host.hidden = !opening;
    pill.setAttribute('aria-expanded', String(opening));
    if (opening) {
      list.hidden = false;
      list.innerHTML = '<p class="muted">加载评论…</p>';
      run(() => load(null, true));
    } else {
      target();
      floors = {items:[], remaining:post.comment_count};
      render();
      const anchor = detail ? heading : pill;
      if (anchor.getBoundingClientRect().top < 80) anchor.scrollIntoView({block: 'center'});
    }
  }
  pill.onclick = () => {
    if (!detail || collapsed) toggle();
    if (detail) host.scrollIntoView({block: 'start'});
  };
  host.onclick = event => {
    const button = event.target.closest('button[type=button]');
    if (!button || busy) return;
    event.stopPropagation();
    const key = button.dataset;
    if ('fold' in key) return toggle();
    if ('abandon' in key) { target(); input.focus(); return; }
    const floor = floors.items.find(f => f.id === Number(button.closest('[data-floor]')?.dataset.floor));
    if ('more' in key) return run(() => load(floor));
    if ('foldThread' in key) {
      if (reply?.floor === floor && reply.comment !== floor) target();
      floor.replies.remaining += floor.replies.items.length;
      floor.replies.items = [];
      render();
      const anchor = list.querySelector(`[data-floor="${floor.id}"]`);
      if (anchor.getBoundingClientRect().bottom < 100) anchor.scrollIntoView({block:'center'});
      return;
    }
    const line = button.closest('[data-comment]');
    const id = Number(line.dataset.comment);
    const comment = floor.id === id ? floor : floor.replies.items.find(c => c.id === id);
    if ('reply' in key) { target(comment, floor); input.focus(); return; }
    if ('reportComment' in key) return reportComment(comment);
    if ('like' in key) return toggleLike(comment);
    if ('deleteComment' in key) {
      line.querySelector('.comment-actions').innerHTML =
        '<span>同时删除这条评论下的回复？</span><button type="button" data-confirm-delete>确认删除</button><button type="button" data-cancel-delete>取消</button>';
    }
    if ('cancelDelete' in key) render();
    if ('confirmDelete' in key) run(async () => {
      const data = await api('/comments/' + id, {method:'DELETE'});
      if (reply?.floor === floor) target();
      totals(data);
      if (comment === floor) {
        floors.items = floors.items.filter(c => c.id !== id);
        floors.items.forEach(c => { if (c.id > id) c.floor--; });
        if (!floors.items.length && floors.remaining) return load(null, true);
        render();
      } else await load(floor, true);
    });
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (!input.value.trim()) return input.focus();
    run(async () => {
      input.readOnly = true;
      try {
        const data = await api(url + '/comments', {method:'POST',
          body:{content:input.value, parent_id:reply?.comment.id ?? null}});
        if (!host.isConnected) return;
        totals(data);
        input.value = '';
        if (reply) reply.floor.replies.items.unshift(data.comment);
        else {
          floors.items.unshift({...data.comment, floor:data.floors, replies:{items:[], remaining:0}});
          if (collapsed) {
            collapsed = false;
            floors.remaining = data.floors - 1;
            pill.setAttribute('aria-expanded','true');
          }
        }
        target();
        render();
        list.querySelector(`[data-comment="${data.id}"]`).scrollIntoView({block:'nearest'});
      } finally { input.readOnly = false; }
    });
  };
  if (detail) run(() => load(null, true));
  else toggle();
}
