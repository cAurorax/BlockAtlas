import { $, api, esc, modal, openModal, state, toast } from '../app/player-client.js';
import { item } from '../shared/items.js';

export function reportButton(post) {
  const pending = post.my_report_pending;
  return `<button type="button" class="ghost small post-report" data-report="${post.id}"
    ${pending ? 'disabled title="已提交，等待管理员审核"' : 'aria-haspopup="dialog" title="举报帖子"'}>
    ${item('notice', 16)}${pending ? '已举报' : '举报'}</button>`;
}

export function commentReportButton(comment) {
  const pending = comment.my_report_pending;
  return `<button type="button" data-report-comment="${comment.id}"
    ${pending ? 'disabled title="已提交，等待管理员审核"' : 'aria-haspopup="dialog" title="举报评论"'}>
    ${pending ? '已举报' : '举报'}</button>`;
}

export function reportComment(comment) {
  if (comment.my_report_pending || comment.user_id === state.user.id) return;
  openReport(comment, true);
}

function openReport(post, isComment = false) {
  const kind = isComment ? '评论' : '帖子';
  const path = isComment ? 'comments' : 'posts';
  const attribute = isComment ? 'data-report-comment' : 'data-report';
  const renderButton = isComment ? commentReportButton : reportButton;
  const title = isComment ? post.content : post.title || post.content.split('\n')[0].slice(0, 80) || '媒体帖';
  openModal('举报' + kind, `
    <form id="flag">
      <div class="report-target"><small>${esc(post.nickname)} · ${kind} #${post.id}</small><strong>${esc(title)}</strong></div>
      <label>举报理由
        <select name="category" autofocus>
          <option value="">请选择理由或在下方填写</option>
          <option>垃圾广告</option><option>辱骂骚扰</option><option>诈骗或恶意链接</option>
          <option>侵犯隐私</option><option>不适宜内容</option><option>侵权搬运</option>
        </select>
      </label>
      <label>问题说明
        <textarea name="reason" rows="3" maxlength="250" placeholder="${isComment ? '请补充评论中的问题' : '例如相关段落或视频时间点'}"></textarea>
      </label>
      <div class="report-actions">
        <small>合计 <span data-count>0</span> / 250</small>
        <button type="button" class="ghost">取消</button>
        <button type="submit" class="primary" disabled>提交举报</button>
      </div>
    </form>`, 'notice');
  const form = $('#flag');
  const submit = $('button[type=submit]', form);
  const cancel = $('button[type=button]', form);
  const count = $('[data-count]', form);
  const { category, reason } = form.elements;
  const message = () => [category.value, reason.value.trim()].filter(Boolean).join(' · ');
  cancel.onclick = () => modal.close();
  form.oninput = () => {
    const length = Array.from(message()).length;
    count.textContent = length;
    count.classList.toggle('over-limit', length > 250);
    submit.disabled = !length || length > 250;
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    const text = message();
    if (submit.disabled || !text) return;
    submit.disabled = cancel.disabled = category.disabled = reason.disabled = true;
    submit.textContent = '提交中…';
    try {
      const result = await api(`/${path}/${post.id}/report`, { method: 'POST', body: { reason: text } });
      post.my_report_pending = true;
      document.querySelectorAll(`[${attribute}="${post.id}"]`).forEach((button) => {
        button.outerHTML = renderButton(post);
      });
      if (!form.isConnected) return;
      modal.close();
      toast(result.duplicate ? '已提交过举报，正在等待审核' : '举报已提交，等待管理员审核');
    } catch (error) {
      submit.disabled = cancel.disabled = category.disabled = reason.disabled = false;
      submit.textContent = '提交举报';
      if (form.isConnected) toast(error.message);
    }
  };
}

export function bindReports() {
  document.querySelectorAll('[data-report]:enabled').forEach((button) => {
    button.onclick = () => {
      const post = state.posts.find((entry) => entry.id === Number(button.dataset.report));
      if (post && post.user_id !== state.user.id) openReport(post);
    };
  });
}
