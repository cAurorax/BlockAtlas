import { api, esc, modal, openModal } from '../app/player-client.js';

export async function addWithDependencies(slug) {
  const result = await api('/library/quick-add', { method: 'POST', body: { slug, preview_changes: true } });
  return reviewVersions(result);
}

export async function reviewVersions(result) {
  if (!result.token) return result;
  const accepted = await new Promise(resolve => {
    openModal('确认调整组件版本', `
      <p>加入 ${esc(result.added)} 需要调整以下版本</p>
      <ul>${result.changes.map(change => `<li>${esc(change)}</li>`).join('')}</ul>
      ${result.auto_deps.length ? `<p>同时补齐 ${esc(result.auto_deps.join('、'))}</p>` : ''}
      <div class="actions"><button id="confirm-versions">确认加入</button>
      <button id="cancel-versions" class="ghost">取消</button></div>`);
    modal.addEventListener('close', () => resolve(false), {once:true});
    modal.querySelector('#confirm-versions').onclick = () => { resolve(true); modal.close(); };
    modal.querySelector('#cancel-versions').onclick = () => modal.close();
  });
  if (!accepted) return null;
  return api('/pack/dependencies/apply', {method:'POST',body:{token:result.token}});
}

export function validationBlock(report) {
  if (!report) return '';
  const problems = report.issues.filter(row => row.severity !== 'info');
  if (!report.pending.length && !problems.length) return '';
  return `<section class="dependency-review">
    ${problems.map(row => `<div class="issue ${row.severity === 'error' ? 'bad' : 'warn'}"><b>${esc(row.message)}</b></div>`).join('')}
    ${report.pending.length ? `<p class="hint">同步时核验完整 JAR · ${esc(report.pending.join('、'))}</p>` : ''}
    <div id="dependency-decision" aria-live="polite">
      <button type="button" class="small" id="resolve-versions">${report.status === 'blocked' ? '查找兼容版本' : '联网核验依赖'}</button>
    </div>
  </section>`;
}

export function bindResolution(root, update) {
  const button = root.querySelector('#resolve-versions');
  if (!button) return;
  const panel = button.parentElement;
  button.onclick = () => lookup('');
  async function lookup(keep) {
    panel.replaceChildren(button);
    button.disabled = true;
    button.textContent = '正在核对版本与依赖…';
    try {
      const plan = await api('/pack/dependencies/plan' + (keep ? '?keep=' + encodeURIComponent(keep) : ''), {method:'POST',body:{}});
      if (!panel.isConnected) return;
      if (!plan.token) {
        panel.textContent = plan.validation.pending.length
          ? '没有需要变更的版本，部分声明仍需在同步时核验。' : '没有发现需要调整的版本。';
        return;
      }
      panel.innerHTML = `
        ${plan.reasons.map(row => `<p>${esc(row.message)}</p>`).join('')}
        <ul>${plan.changes.map(change => `<li>${esc(change)}</li>`).join('')}</ul>
        <button class="small" id="apply-versions">应用到草稿</button>
        ${plan.alternatives.map(slug => `<button class="small ghost" data-keep-version="${esc(slug)}">保留 ${esc(slug)}，查找其他组合</button>`).join('')}
        <button class="small ghost" id="cancel-versions">取消</button>`;
      panel.querySelectorAll('[data-keep-version]').forEach(option => {
        option.onclick = () => lookup(option.dataset.keepVersion);
      });
      panel.querySelector('#apply-versions').onclick = () => update('/pack/dependencies/apply', {token:plan.token});
      panel.querySelector('#cancel-versions').onclick = () => {
        button.disabled = false;
        button.textContent = '重新解析';
        panel.replaceChildren(button);
      };
    } catch (error) {
      button.disabled = false;
      button.textContent = '重试';
      const hint = document.createElement('p');
      hint.textContent = error.message;
      panel.replaceChildren(hint, button);
    }
  };
}
