import { $, api, esc, state, toast } from '../app/player-client.js';
import { bindPostPhotos } from './post-photos.js';
import { bindComments } from './comments.js';
import { bindReports, reportButton } from './post-reports.js';
import { item } from '../shared/items.js';
import { packCard } from '../packs/pack-posts.js';
import { filterBar as postFilterBar, bindPostFilter } from './post-fields.js';
import { avatarUrl } from '../shared/avatars.js';
import { videoTimelineMarkup, mountVideoTimelines } from '../shared/video-timeline.js';

export function createPostControls({ openPhotos, date, visibility, editor, navigate, confirmAction, refreshPostList }) {
  let pageReq = 0;
  function filterBar() {
    return postFilterBar(state.filters, esc);
  }
  function refreshMyPostCount() {
    const count = $('#ps-posts');
    if (count)
      api('/posts?scope=mine&page=1')
        .then((data) => {
          if (count.isConnected) count.textContent = data.total;
        })
        .catch(() => {});
  }
  function bindFilter() {
    return bindPostFilter($('#filter'), state.filters, state.posts, esc, toast, (filters, reset) => {
      pageReq++;
      state.filters = filters;
      if (reset) state.category = 'all';
      state.page = 1;
      refreshPostList();
    });
  }
  function pager(total, size = 12) {
    const pages = Math.max(1, Math.ceil(total / size));
    return `<div class="pagination"><button class="small ghost" id="previous" ${state.page <= 1 ? 'disabled' : ''}>上一页</button><small>${state.page} / ${pages} 页 · 共 ${total} 条</small><button class="small ghost" id="next" ${state.page >= pages ? 'disabled' : ''}>下一页</button></div>`;
  }
  function bindPager() {
    const prev = $('#previous'),
      next = $('#next');
    const step = async (delta) => {
      const target = state.page + delta;
      if (target < 1 || (delta < 0 ? prev.disabled : next.disabled)) return;
      const oldPage = state.page;
      const oldPrevDisabled = prev.disabled,
        oldNextDisabled = next.disabled;
      const req = ++pageReq;
      prev.disabled = next.disabled = true;
      state.page = target;
      try {
        await refreshPostList();
      } finally {
        if (prev.isConnected) {
          if (req === pageReq && state.page === target) state.page = oldPage;
          prev.disabled = oldPrevDisabled;
          next.disabled = oldNextDisabled;
        }
      }
    };
    prev.onclick = () => step(-1);
    next.onclick = () => step(1);
  }
  function starScoreMarkup(post) {
    return post.rating_count
      ? `${item('star', 17)} ${post.rating_avg.toFixed(1)} <small>(${post.rating_count})</small>`
      : '<span class="muted">暂无评分</span>';
  }
  function starRaterMarkup(post, own) {
    const score = starScoreMarkup(post);
    const stars =
      !own && !post.hidden
        ? `<span class="star-rater" data-rate-post="${post.id}" role="group" aria-label="给动态评分">${[1, 2, 3, 4, 5].map((n) => `<button type="button" class="star-btn ${Number(post.my_rating || 0) >= n ? 'on' : ''}" data-star="${n}" aria-label="${n} 星" title="${n} 星">${item('star', 19)}</button>`).join('')}</span>`
        : '';
    return `<span class="post-score">${score}</span>${stars}`;
  }
  function syncPostRatingUI(updated) {
    if (!updated) return;
    const idx = state.posts.findIndex((p) => p.id === updated.id);
    if (idx >= 0) {
      state.posts[idx] = {
        ...state.posts[idx],
        rating_avg: updated.rating_avg,
        rating_count: updated.rating_count,
        my_rating: updated.my_rating,
      };
    }
    document.querySelectorAll(`[data-post-id="${updated.id}"]`).forEach((cardEl) => {
      const scoreEl = cardEl.querySelector('.post-score');
      if (scoreEl) scoreEl.innerHTML = starScoreMarkup(updated);
      const mine = Number(updated.my_rating || 0);
      cardEl.querySelectorAll('.star-rater [data-star]').forEach((btn) => {
        btn.classList.toggle('on', mine >= Number(btn.dataset.star));
      });
    });
  }

  function card(post, detail = false) {
    const own = post.user_id === state.user.id;
    const controls = own
      ? `<details class="post-options"><summary aria-label="更多帖子操作" title="更多帖子操作">···</summary><div><button data-edit="${post.id}">编辑帖子</button><button data-delete="${post.id}">删除帖子</button></div></details>`
      : reportButton(post);
    const heat = `<span class="post-heat" title="浏览人数"><img src="/static/vanilla/item/blaze_powder.png" alt="浏览人数" width="18" height="18"><span>${post.views ?? 0}</span></span>`;
    const lines = post.content.split('\n'),
      title = post.title || lines.shift() || '';
    const body = post.title ? post.content : lines.join('\n').trim(),
      split = !!post.title || title.length <= 70;
    const titleText = esc((split ? title : post.content) || '查看媒体帖');
    const titleMarkup = detail ? titleText : `<a href="#post/${post.id}" class="post-open">${titleText}</a>`;
    const tag = post.tags.map((t) => `<span>#${esc(t)}</span>`).join(' ');
    const hasVideo = post.media.some((x) => x.kind === 'video');
    const videoPoster = post.media.some((x) => x.kind === 'video' && post.content.includes('林场日志'))
      ? '/static/images/tree.png'
      : '';
    const visPill =
      post.visibility === 'public' ? '' : `<span class="post-vis-pill">${visibility[post.visibility]}</span>`;
    const hiddenPill = post.hidden ? '<span class="badge">已下架</span>' : '';

    if (detail) {
      const media = post.media
        .map((m) => {
          if (m.kind === 'video')
            return videoTimelineMarkup(m.url, { detail: true, poster: videoPoster });
          return `<img src="${esc(m.url)}" alt="${esc(post.nickname)}的实机截图" loading="lazy" data-photo="${esc(m.url)}">`;
        })
        .join('');
      const pack = packCard(post, false);
      return `<article class="post journal-card" data-post-id="${post.id}"><div class="post-head"><a class="avatar author-face" href="#player/${post.user_id}" aria-label="查看${esc(post.nickname)}的主页"><img src="${esc(avatarUrl(post.user_id))}" alt=""></a><div class="author"><a class="author-link" href="#player/${post.user_id}"><strong>${esc(post.nickname)}</strong></a><small>${date(post.created_at)}${post.visibility === 'public' ? '' : ' · ' + visibility[post.visibility]}</small></div>${hiddenPill}${controls}</div>
        ${media ? `<div class="media-grid ${post.media.length === 1 ? 'one' : ''}">${media}</div>` : ''}
        <div class="journal-copy">${split ? `<h3 class="post-text">${titleMarkup}</h3>${body ? `<p>${esc(body)}</p>` : ''}` : `<p class="post-text">${titleMarkup}</p>`}${tag ? `<div class="journal-tags">${tag}</div>` : ''}</div>
        ${pack ? `<div class="post-detail-comps">${pack}</div>` : ''}
        <div class="post-footer">${starRaterMarkup(post, own)}${heat}<button type="button" class="comment-pill" data-comments="${post.id}">${item('chat', 17)} ${post.comment_count}</button></div></article>`;
    }

    const firstMedia = post.media[0];
    const videoMedia = hasVideo ? post.media.find((m) => m.kind === 'video') : null;
    const thumb =
      !hasVideo && firstMedia
        ? `<div class="post-thumb"><img src="${esc(firstMedia.url)}" alt="${esc(post.nickname)}的实机截图" loading="lazy" data-photo="${esc(firstMedia.url)}">${post.media.length > 1 ? `<span class="thumb-count">+${post.media.length - 1}</span>` : ''}</div>`
        : '';
    const showcase = videoMedia
      ? `<div class="post-video-showcase">${videoTimelineMarkup(videoMedia.url, { detail: false, poster: videoPoster })}</div>`
      : '';
    const packPill = packCard(post, true);
    const compRow = packPill ? `<div class="post-comp-row">${packPill}</div>` : '';
    const excerptBody = split ? body : '';

    return `<article class="post journal-card ${thumb ? 'has-thumb' : 'no-thumb'} ${showcase ? 'has-video-timeline' : ''}" data-post-id="${post.id}">
      <div class="post-main">
        <div class="post-title-row"><span class="post-accent" aria-hidden="true"></span><h3 class="post-text">${titleMarkup}</h3>${hiddenPill}${controls}</div>
        <div class="post-meta-row"><a class="avatar author-face" href="#player/${post.user_id}" aria-label="查看${esc(post.nickname)}的主页"><img src="${esc(avatarUrl(post.user_id))}" alt=""></a><a class="author-link" href="#player/${post.user_id}"><strong>${esc(post.nickname)}</strong></a><span class="post-date">${date(post.created_at)}</span>${visPill}${tag ? `<div class="journal-tags">${tag}</div>` : ''}</div>
        ${excerptBody ? `<p class="post-excerpt">${esc(excerptBody)}</p>` : ''}
        ${showcase}
        ${compRow}
        <div class="post-footer">${starRaterMarkup(post, own)}${heat}<button type="button" class="comment-pill" data-comments="${post.id}">${item('chat', 17)} ${post.comment_count}</button></div>
      </div>
      ${thumb}
    </article>`;
  }
  // A contextual post menu closes after a command, on outside click, or with Escape.
  document.addEventListener('click', (e) => {
    document.querySelectorAll('.post-options[open]').forEach((menu) => {
      if (!menu.contains(e.target) || e.target.closest('button')) menu.open = false;
    });
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return;
    const menu = document.querySelector('.post-options[open]');
    if (menu) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
  function bindPosts() {
    document.querySelectorAll('.journal-card').forEach((el) => {
      el.onclick = (e) => {
        if (
          e.target.closest('a,button,details,select,input,img,video,.star-rater,.vt-player,.discussion') ||
          window.getSelection()?.toString()
        )
          return;
        el.querySelector('.post-open')?.click();
      };
    });
    mountVideoTimelines(document, { toast });

    bindReports();
    document
      .querySelectorAll('[data-edit]')
      .forEach((b) => (b.onclick = () => editor(state.posts.find((p) => p.id === Number(b.dataset.edit)))));
    document.querySelectorAll('[data-delete]').forEach(
      (b) =>
        (b.onclick = () =>
          confirmAction(
            '删除动态',
            '删除后，图片、评论和评分将一并删除，无法恢复。',
            async () => {
              await api('/posts/' + b.dataset.delete, { method: 'DELETE' });
            },
            async () => {
              if (state.view === 'post') {
                const { atlasFrom, filters } = history.state || {};
                const origin = ['mine', 'friendsFeed', 'feed'].includes(atlasFrom) ? atlasFrom : 'mine';
                await navigate(origin, true, filters);
              } else await refreshPostList();
              refreshMyPostCount();
              toast('动态已删除');
            },
          )),
    );
    document.querySelectorAll('.star-rater [data-star]').forEach((btn) => {
      btn.onclick = async () => {
        const box = btn.closest('.star-rater');
        const pid = box?.dataset.ratePost;
        const score = Number(btn.dataset.star);
        if (!pid || !score) return;
        const groupBtns = [...box.querySelectorAll('[data-star]')];
        groupBtns.forEach((b) => {
          b.disabled = true;
        });
        try {
          const updated = await api('/posts/' + pid + '/rating', { method: 'PUT', body: { score } });
          syncPostRatingUI(updated);
          toast(`已给出 ${score} 星评分`);
        } catch (e) {
          toast(e.message);
        } finally {
          groupBtns.forEach((b) => {
            b.disabled = false;
          });
        }
      };
    });
    document.querySelectorAll('[data-rate]').forEach(
      (s) =>
        (s.onchange = async () => {
          if (!s.value) return;
          s.disabled = true;
          try {
            const updated = await api('/posts/' + s.dataset.rate + '/rating', {
              method: 'PUT',
              body: { score: Number(s.value) },
            });
            syncPostRatingUI(updated);
            toast('评分已保存');
          } catch (e) {
            toast(e.message);
          } finally {
            s.disabled = false;
          }
        }),
    );
    bindComments({ state, api, esc, toast, date });
    bindPostPhotos(document, state.posts, openPhotos);
  }

  return { card, bindPosts, pager, bindPager, filterBar, bindFilter, refreshMyPostCount };
}
