import { item } from '../shared/items.js';
import { mountPickup } from './pickup-form.js';
import { bindDirectorySync } from './directory-sync.js';
import { renderProjects } from './pack-projects.js';
import { renderPresetBar } from './pack-presets.js';
import { renderPackRadar } from './pack-radar.js';

export function createBenchView({
  $,
  state,
  api,
  esc,
  toast,
  head,
  modal,
  openModal,
  confirmAction,
  navigate,
  asset,
  removeShader,
  publishCommit,
  openConflictGraph,
  openSharePackTo,
  compose,
}) {
  async function benchView() {
    if (state.view !== 'bench') return;
    const host = $('#content');
    const request = Symbol();
    host.benchRequest = request;
    const [s, rows] = await Promise.all([api('/pack'), api('/library')]);
    const dict = { ...Object.fromEntries(rows.map((x) => [x.slug, x])), ...(s.pins || {}) };
    if (!host.isConnected || host.benchRequest !== request || state.view !== 'bench') return;
    const shaderRows = (s.shaders || []).map((k) => ({ key: k, ...(s.shader_pins?.[k] || {}) }));
    const components = `<details class="pack-component-group" open><summary>${item('mod')}Mod · ${s.mods.length}</summary><div class="pack-scroll" tabindex="0" aria-label="草稿 Mod">${s.mods.map((k) => `<div class="packrow"><img src="${asset(dict[k]?.icon) || '/static/vanilla/item/diamond_pickaxe.png'}" alt=""><strong>${esc(dict[k]?.title || k)}<small>${esc(dict[k]?.version || '')}</small></strong><button class="small ghost" data-op="${s.locks.includes(k) ? 'unlock' : 'lock'}" data-k="${esc(k)}">${s.locks.includes(k) ? '已锁定' : '锁定'}</button><button class="small ghost" data-op="remove" data-k="${esc(k)}" ${s.locks.includes(k) ? 'disabled title="解锁后可以移除"' : ''}>移除</button></div>`).join('') || '<p class="hint">当前草稿没有 Mod</p>'}</div></details><details class="pack-component-group pack-shader-group" open><summary>${item('shaders')}光影包 · ${shaderRows.length}</summary><div class="pack-scroll" tabindex="0" aria-label="草稿光影包">${shaderRows.map((x) => `<div class="packrow"><img src="${asset(x.thumbnail_url) || '/static/vanilla/item/amethyst_shard.png'}" alt=""><strong>${esc(x.title || x.name || x.key)}<small>${esc(x.version || '')}</small></strong><button class="small ghost" data-remove-shader="${esc(x.key)}">移除</button></div>`).join('') || '<p class="hint">当前草稿没有光影包</p>'}</div></details>`;
    const changes = [
      ...(s.diff?.added || []).map((k) => '＋ ' + k),
      ...(s.diff?.removed || []).map((k) => '− ' + k),
    ];
    const origin = `<div class="pack-origin"><small>来源 · ${esc(s.origin?.label || '我的草稿')}</small>
    ${changes.length ? `<span>${esc(changes.join('　'))}</span>` : ''}</div>`;
    const initial = !host.querySelector('#pack-components');
    const reloadBench = () => host.isConnected && benchView();
    if (initial) {
      host.innerHTML =
        head(
          '工作台',
          'Java 1.20.1 · Fabric 0.19.4',
          `<div class="page-head-actions pack-actions">
     <button class="small ghost" id="pack-pickup">${item('filled')}取包</button>
     <button class="small ghost" id="share-pack">${item('friends')}分享给好友</button>
     <button id="pack-export">${item('files')}导出整合包</button>
   </div>`,
        ) +
        `
     <div id="pack-projects-bar"></div>
     <div id="pack-presets-bar"></div>
     <div id="pack-radar-slot"></div>
     <div class="benches">
       <section class="panel pack-inventory">
         <div class="pack-toolbar"><h3>${item('bench', 24)}草稿组件</h3>
           <button type="button" class="small ghost" id="conflict-map">${item('link', 18)}依赖与冲突</button>
           <button id="go-library" class="small ghost">添加资源</button>
           <button class="small" id="sync-pack-shaders">目录同步</button>
         </div>
         <div class="hint" role="status" id="pack-install-status" hidden></div>
         <input type="search" id="pack-search" aria-label="筛选草稿组件" placeholder="搜索 Mod 或光影包">
         <div id="pack-components">${components}</div>
         <p class="hint" hidden id="pack-no-result">没有匹配的组件。</p>
         ${origin}
         <div class="pack-toolbar"><p id="pack-last"></p><button class="small ghost" data-op="undo" ${s.history.length ? '' : 'disabled'}>撤销上一轮</button></div>
       </section>
     </div>`;
    } else {
      const list = host.querySelector('#pack-components');
      if (list._markup !== components) {
        const old = [...list.children].map((group) => ({
          open: group.open,
          scroll: group.querySelector('.pack-scroll').scrollTop,
        }));
        list.innerHTML = components;
        [...list.children].forEach((group, i) => {
          if (!old[i]) return;
          group.open = old[i].open;
          group.querySelector('.pack-scroll').scrollTop = old[i].scroll;
        });
      }
      host.querySelector('.pack-origin').outerHTML = origin;
    }
    host.querySelector('#pack-components')._markup = components;
    host.querySelector('[data-op="undo"]').disabled = !s.history.length;
    const search = host.querySelector('#pack-search');
    const filterComponents = () => {
      const q = search.value.trim().toLowerCase();
      let matches = 0;
      host.querySelectorAll('.pack-component-group').forEach((group) => {
        let found = false;
        group.querySelectorAll('.packrow').forEach((row) => {
          const name =
            row.querySelector('strong').textContent + ' ' + (row.querySelector('[data-k]')?.dataset.k || '');
          row.hidden = !name.toLowerCase().includes(q);
          if (!row.hidden) {
            matches++;
            found = true;
          }
        });
        group.hidden = !!q && !found;
        if (q && found) group.open = true;
      });
      host.querySelector('#pack-no-result').hidden = !q || matches > 0;
    };
    search.oninput = filterComponents;
    filterComponents();
    $('#pack-last').textContent = s.last || '';
    $('[data-op="undo"]', host).disabled = !s.history.length;
    document.querySelectorAll('[data-remove-shader]').forEach(
      (b) =>
        (b.onclick = async () => {
          try {
            await removeShader(s.shaders, b.dataset.removeShader);
            await reloadBench();
          } catch (e) {
            toast(e.message);
          }
        }),
    );
    bindDirectorySync(host, s, { api, esc, toast, openModal, modal, navigate, reload: reloadBench });
    $('#go-library').onclick = () => navigate('library');
    const projectBar = $('#pack-projects-bar');
    const refreshProjects = () => projectBar.isConnected && projectBar.refreshProjects?.();
    const projectsReady = renderProjects(projectBar, {
      api,
      toast,
      esc,
      openModal,
      modal,
      onReload: reloadBench,
      publish: publishCommit,
      askMerge: (text) => {
        modal.close();
        compose(text);
      },
    });
    if (initial)
      renderPresetBar($('#pack-presets-bar'), {
        api,
        openModal,
        confirmAction,
        toast,
        esc,
        onReload: reloadBench,
        onSaved: refreshProjects,
      });
    const onOpenConflicts = () => openConflictGraph({ onChanged: reloadBench }).catch((e) => toast(e.message));
    $('#conflict-map').onclick = onOpenConflicts;
    renderPackRadar($('#pack-radar-slot'), {
      api,
      toast,
      esc,
      onReload: reloadBench,
      onSaved: refreshProjects,
      onOpenConflicts,
    });
    let pendingRequest;
    async function act(op, value = '', onError = toast) {
      if (!pendingRequest || pendingRequest.op !== op || pendingRequest.value !== value) {
        pendingRequest = {
          op,
          value,
          request_id: Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-'),
        };
      }
      try {
        await api('/pack/action', { method: 'POST', body: pendingRequest });
        await reloadBench();
        return true;
      } catch (e) {
        onError(e.message);
      }
    }
    host.querySelectorAll('[data-op]').forEach((b) => (b.onclick = () => act(b.dataset.op, b.dataset.k)));
    $('#pack-pickup').onclick = () => {
      openModal('取包', '<form class="pack-delivery" id="pack-pickup-form"></form>', 'saved');
      const form = modal.querySelector('#pack-pickup-form');
      mountPickup(form, modal.querySelector('#dialog-heading img'), async (code) => {
        const preset = await api('/pack/pickup', { method: 'POST', body: { code } });
        if (!host.isConnected) return;
        if (form.isConnected && modal.open) {
          modal.close();
          toast(preset.already_saved ? `已存方案中已有「${preset.name}」` : `已添加到方案「${preset.name}」`);
        }
        await host.querySelector('#pack-presets-bar')?.refreshPresets?.();
      });
    };
    $('#share-pack').onclick = () => openSharePackTo().catch((e) => toast(e.message));
    $('#pack-export').onclick = exportPack;
    await projectsReady;
  }

  async function exportPack(event) {
    const trigger = event.currentTarget;
    if (trigger.disabled) return;
    trigger.disabled = true;
    try {
      const bundle = await api('/pack/export', { method: 'POST' });
      if (!trigger.isConnected) return;
      openModal(
        '整合包已生成',
        `<div class="pack-delivery">
     <label for="pickup-token">取包码 · 24 小时内有效</label>
     <input id="pickup-token" readonly value="${esc(bundle.code)}" spellcheck="false">
     <div>
       <button class="ghost" data-copy-pack="code">复制取包码</button>
       <button class="ghost" data-copy-pack="link">复制下载链接</button>
     </div>
     <output aria-live="polite"></output>
     <a class="download" download href="${esc(bundle.url)}">${item('filled', 22)}下载 .mrpack</a>
     <small>好友在工作台点击「取包」即可下载。<a href="/pickup" target="_blank" rel="noopener">免登录取包</a></small>
   </div>`,
        'bench',
      );
      const token = $('#pickup-token'),
        status = $('.pack-delivery output');
      token.onclick = () => token.select();
      modal.querySelectorAll('[data-copy-pack]').forEach(
        (button) =>
          (button.onclick = async () => {
            const link = button.dataset.copyPack === 'link';
            const value = link ? new URL(bundle.url, location.href).href : bundle.code;
            try {
              await navigator.clipboard.writeText(value);
              status.textContent = link ? '下载链接已复制' : '取包码已复制';
            } catch {
              token.value = value;
              token.labels[0].textContent = link ? '下载链接 · 24 小时内有效' : '取包码 · 24 小时内有效';
              token.select();
              status.textContent = '已选中，请手动复制';
            }
          }),
      );
    } catch (e) {
      toast(e.message);
    } finally {
      trigger.disabled = false;
    }
  }

  return benchView;
}
