import { $, api, esc, state, toast } from '../app/player-client.js';
import { item } from '../shared/items.js';
import { renderPortalLeft, renderPortalRight, portalTags } from '../app/portal-widgets.js';
import { currentSearch, resultHeading } from '../app/quick-search.js';
import { mountVoxelDiorama, mountPixelParticles, bindTiltCards } from '../shared/voxel-3d.js';

export function createFeedView({ query, navigate, head, editor, refreshPostList, card, bindPosts, pager, bindPager, filterBar, bindFilter }) {
  let feedObserver;
  function continueFeed(stream, result, params, request) {
    const more = stream.parentElement.querySelector('.feed-more');
    more.hidden = result.next_offset == null;
    if (more.hidden) return;
    more.disabled = false;
    more.textContent = '加载更多动态';
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) append();
    }, { rootMargin: '240px' });
    feedObserver = observer;
    async function append() {
      if (more.disabled || request !== feedRequest || !more.isConnected) return;
      observer.disconnect();
      more.disabled = true;
      more.textContent = '加载中…';
      try {
        const batch = await api('/posts?' + query({
          ...params, snapshot: result.snapshot, offset: result.next_offset,
        }));
        if (request !== feedRequest || !more.isConnected) return;
        state.posts.push(...batch.items);
        stream.insertAdjacentHTML('beforeend', batch.items.map((post) => card(post)).join(''));
        bindPosts();
        bindTiltCards(stream, '.journal-card', 1.8);
        continueFeed(stream, batch, params, request);
      } catch (e) {
        if (request !== feedRequest || !more.isConnected) return;
        more.disabled = false;
        const expired = e.message.includes('已过期');
        more.textContent = expired ? '刷新广场' : '重试加载';
        if (expired) more.onclick = refreshPostList;
        toast(e.message);
      }
    }
    more.onclick = append;
    observer.observe(more);
  }

  let feedRequest = 0;
  async function feedView() {
    const request = ++feedRequest;
    const scope = state.view === 'mine' ? 'mine' : state.view === 'friendsFeed' ? 'friends' : 'all';
    const entry = state.view;
    const feedTarget = entry === 'friendsFeed' ? $('#friends-body') : $('#content');
    const search = currentSearch();
    if (search) state.filters = { q: search.term };
    feedObserver?.disconnect();
    const params = { ...state.filters, page: state.page, scope, category: state.category };
    if (entry === 'feed' && !search) params.stream = true;
    const result = await api('/posts?' + query(params));
    if (!feedTarget.isConnected || state.view !== entry || request !== feedRequest) return;
    const lastPage = Math.max(1, Math.ceil(result.total / result.page_size));
    if (state.page > lastPage) {
      state.page = lastPage;
      return feedView();
    }
    state.posts = result.items;
    const publicFeed = state.view === 'feed',
      title = publicFeed ? '玩家广场' : state.view === 'mine' ? '我的发布' : '好友';
    const anyFilters = Object.values(state.filters).some(Boolean);

    if (search) {
      let stream = feedTarget.querySelector('#journal-stream');
      if (!stream) {
        feedTarget.innerHTML = `<section class="journal quick-post-results">${resultHeading(search, esc)}
          <div class="journal-stream" id="journal-stream"></div></section>`;
        stream = feedTarget.querySelector('#journal-stream');
      }
      $('#search-summary').textContent = result.total.toLocaleString('zh-CN') + ' 条动态';
      stream.innerHTML =
        result.items.map((p) => card(p)).join('') || '<div class="empty">没有找到匹配的动态。</div>';
      stream.parentElement.querySelector('.pagination')?.remove();
      if (result.total > result.page_size) {
        stream.insertAdjacentHTML('afterend', pager(result.total, result.page_size));
        bindPager();
      }
      bindPosts();
      bindTiltCards(stream, '.journal-card', 1.8);
      return;
    }

    // Keep the hero, side widgets and any unsubmitted filter text mounted.
    const existing = feedTarget.querySelector('.journal .journal-stream');
    if (existing) {
      existing.innerHTML =
        result.items.map((p) => card(p)).join('') || '<div class="empty">这里还没有动态。</div>';
      existing.querySelectorAll('.journal-card').forEach((el, i) => el.style.setProperty('--i', i));
      bindPosts();
      bindTiltCards(existing, '.journal-card', publicFeed ? 1.8 : 2);
      existing.parentElement.querySelector('.pagination')?.remove();
      if (publicFeed) continueFeed(existing, result, params, request);
      else if (result.total > 12) {
        existing.insertAdjacentHTML('afterend', pager(result.total));
        bindPager();
      }
      $('#filter-toggle').textContent = anyFilters ? '搜索与筛选 · 已应用' : '搜索与筛选';
      if (publicFeed) {
        feedTarget.querySelectorAll('[data-pcat]').forEach((btn) => {
          const active = btn.dataset.pcat === state.category;
          btn.classList.toggle('active', active);
          btn.setAttribute('aria-pressed', String(active));
        });
        $('.portal-tag-cloud').innerHTML = portalTags(result.items, esc);
      } else {
        $('.journal-bar h2').innerHTML =
          `${anyFilters ? '筛选结果' : '最新动态'} <small>${result.total}</small>`;
      }
      return;
    }
    if (!publicFeed) {
      const heading = entry === 'mine' ? head(title, '', '<button id="create-post">' + item('edit') + '发布动态</button>') : '';
      feedTarget.innerHTML =
        `<section class="journal">${heading}<div class="journal-bar"><h2>${anyFilters ? '筛选结果' : '最新动态'} <small>${result.total}</small></h2><button class="filter-trigger" id="filter-toggle" aria-expanded="${anyFilters}" aria-controls="filter-panel">搜索与筛选${anyFilters ? ' · 已应用' : ''}</button></div><div id="filter-panel" ${anyFilters ? '' : 'hidden'}>${filterBar()}</div><div class="journal-stream">${result.items.map((p) => card(p)).join('') || '<div class="empty">这里还没有动态。</div>'}</div>${result.total > 12 ? pager(result.total) : ''}</section>`;
      feedTarget.querySelectorAll('.journal-card').forEach((el, i) => el.style.setProperty('--i', i));
      bindTiltCards(feedTarget, '.journal-card', 2.0);
      $('#filter-toggle').onclick = (e) => {
        const panel = $('#filter-panel');
        panel.hidden = !panel.hidden;
        e.currentTarget.setAttribute('aria-expanded', String(!panel.hidden));
        if (!panel.hidden) panel.querySelector('input').focus();
      };
      bindFilter();
      if (result.total > 12) bindPager();
      bindPosts();
      if (entry === 'mine') $('#create-post').onclick = () => editor();
      return;
    }

    const quickTabs = [
      ['all', '全部', 'all'],
      ['recommended', '推荐', 'draft'],
      ['video', '视频', 'video'],
      ['image', '截图', 'shot'],
      ['pack', '整合包', 'bench'],
      ['top', '高分', 'top'],
    ];
    const heroHtml = `<section class="landscape-title portal-hero">
      <div class="portal-hero-inner">
        <div class="hero-copy">
          <h1>玩家广场</h1>
          <p class="hero-meta">Java 1.20.1 · Fabric</p>
          <div class="hero-actions">
            <button id="create-post">${item('draft')}发布动态</button>
            <button type="button" class="ghost hero-sec-btn" data-hero-go="launch">${item('launch')}启动游戏</button>
          </div>
        </div>
        <div class="hero-voxel-stage" aria-label="3D 浮岛方块展示"></div>
      </div>
      <a aria-label="查看封面图来源：Iris" href="https://modrinth.com/mod/iris/gallery" title="封面：Iris / Grand Teton National Park · Continuum" target="_blank" rel="noopener">Iris ↗</a>
    </section>`;

    $('#content').innerHTML = `<section class="journal portal-shell">${heroHtml}
      <div class="portal-layout">
        <aside class="portal-left" id="portal-left"></aside>
        <div class="portal-center">
          <div class="panel portal-catbar">
            <div class="portal-cat-pills" role="group" aria-label="快捷分类">
              ${quickTabs.map(([k, l, icon]) => `<button type="button" class="${k === state.category ? 'active' : ''}" data-pcat="${k}" aria-pressed="${k === state.category}">${item(icon, 18)}${l}</button>`).join('')}
            </div>
            <button class="filter-trigger" id="filter-toggle" aria-expanded="${anyFilters}" aria-controls="filter-panel">搜索与筛选${anyFilters ? ' · 已应用' : ''}</button>
          </div>
          <div id="filter-panel" ${anyFilters ? '' : 'hidden'}>${filterBar()}</div>
          <div class="journal-stream" id="journal-stream"></div>
          <button type="button" class="ghost feed-more" hidden></button>
        </div>
        <aside class="portal-right" id="portal-right"></aside>
      </div>
    </section>`;

    const stream = $('#journal-stream');
    stream.innerHTML =
      result.items.map((p) => card(p)).join('') ||
      '<div class="empty">当前分类暂无动态，切换其他分类看看。</div>';
    stream.querySelectorAll('.journal-card').forEach((el, i) => el.style.setProperty('--i', i));
    bindPosts();
    bindTiltCards(stream, '.journal-card', 1.8);
    mountPixelParticles($('.landscape-title'), { count: 10 });
    mountVoxelDiorama($('.hero-voxel-stage'), { preset: 'skyisland' });
    renderPortalLeft($('#portal-left'), {
      user: state.user,
      posts: result.items,
      api,
      esc,
      navigate,
      onTagPick: (tag) => {
        filterTags.set([tag]);
        $('#filter-panel').hidden = false;
        $('#filter-toggle').setAttribute('aria-expanded', 'true');
        $('#filter').requestSubmit();
      },
    });
    renderPortalRight($('#portal-right'), { api, navigate });

    feedTarget.querySelectorAll('[data-pcat]').forEach(
      (btn) =>
        (btn.onclick = () => {
          state.category = btn.dataset.pcat;
          state.page = 1;
          refreshPostList();
        }),
    );
    feedTarget
      .querySelectorAll('[data-hero-go]')
      .forEach((btn) => (btn.onclick = () => navigate(btn.dataset.heroGo)));
    $('#filter-toggle').onclick = (e) => {
      const panel = $('#filter-panel');
      panel.hidden = !panel.hidden;
      e.currentTarget.setAttribute('aria-expanded', String(!panel.hidden));
      if (!panel.hidden) panel.querySelector('input').focus();
    };
    const filterTags = bindFilter();
    continueFeed(stream, result, params, request);
    $('#create-post').onclick = () => editor();
  }

  return { feedView };
}
