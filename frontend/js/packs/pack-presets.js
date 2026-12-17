import {item} from '../shared/items.js';
export async function renderPresetBar(host, { api, openModal, confirmAction, toast, esc, onReload, onSaved }) {
  if (!host) return;

  let generation = 0;
  host.refreshPresets = paint;
  async function paint() {
    const request = ++generation;
    let items = [];
    try {
      const data = await api('/pack/presets');
      items = data.items || [];
    } catch (error) {
      if (host.isConnected && request === generation) toast(error.message);
    }
    if (!host.isConnected || request !== generation) return;

    const chips = items.length
      ? items
          .map(
            (item) =>
              `<div class="preset-chip" title="${esc(item.note || `${item.count + (item.shader_count || 0)} 个组件`)}">
                <button type="button" class="preset-load" data-preset-load="${item.id}">
                  <span>${esc(item.name)}</span>
                  <small>${item.count} Mod · ${item.shader_count || 0} 光影</small>
                </button>
                <button type="button" class="preset-del" data-preset-del="${item.id}" aria-label="删除方案 ${esc(item.name)}">×</button>
              </div>`,
          )
          .join('')
      : '';

    if(request>1)onSaved?.();
    host.innerHTML = `<section class="panel preset-bar" aria-label="整合包方案与导入">
      <div class="preset-head">
        <div>
          <strong>${item('library')} 已存方案 <small>${items.length}</small></strong>
        </div>
        <div class="preset-actions">
          <button type="button" class="small ghost" id="preset-import-btn">${item("files",18)}导入 .mrpack</button>
          <button type="button" class="small" id="preset-save-btn">${item("draft",18)}存为方案</button>
        </div>
      </div>
      ${chips?`<div class="preset-list">${chips}</div>`:''}
    </section>`;

    host.querySelector('#preset-save-btn').onclick = () => {
      openModal(
        '保存为整合包方案',
        `<form id="preset-save-form">
          <label for="preset-name">方案名称</label>
          <input id="preset-name" name="name" required maxlength="40" placeholder="例如：轻量生存 / 建筑光影 / 好友联机">
          <label for="preset-note">备注说明（选填）</label>
          <input id="preset-note" name="note" maxlength="160" placeholder="记录这套配包的适用场景">
          <div class="modal-actions">
            <button type="submit">保存方案</button>
          </div>
        </form>`,
      );
      const form = document.querySelector('#preset-save-form');
      form.onsubmit = async (e) => {
        e.preventDefault();
        const btn = form.querySelector('button[type=submit]');
        btn.disabled = true;
        try {
          const body = Object.fromEntries(new FormData(form));
          await api('/pack/presets', { method: 'POST', body });
          document.querySelector('#modal')?.close();
          toast('整合包方案已保存');
          await paint();
        } catch (err) {
          toast(err.message);
        } finally {
          btn.disabled = false;
        }
      };
    };

    host.querySelector('#preset-import-btn').onclick = () => {
      openModal(
        '导入外部 .mrpack 整合包',
        `<form id="mrpack-import-form">
          <p class="hint">仅支持 Minecraft 1.20.1 / Fabric 的 Modrinth 整合包（.mrpack），导入后将自动校验依赖与冲突，支持撤销恢复。</p>
          <label for="mrpack-file">选择 .mrpack 文件</label>
          <input id="mrpack-file" name="file" type="file" accept=".mrpack,application/zip" required>
          <div id="mrpack-import-status" class="hint"></div>
          <div class="modal-actions">
            <button type="submit">开始导入到草稿</button>
          </div>
        </form>`,
      );
      const form = document.querySelector('#mrpack-import-form');
      form.onsubmit = async (e) => {
        e.preventDefault();
        const file = form.elements.file.files?.[0];
        if (!file) return;
        const btn = form.querySelector('button[type=submit]');
        const statusEl = document.querySelector('#mrpack-import-status');
        btn.disabled = true;
        statusEl.textContent = '正在解析整合包并核对 Modrinth 版本…';
        try {
          const fd = new FormData();
          fd.append('file', file, file.name);
          const out = await api('/pack/import-mrpack', { method: 'POST', body: fd });
          document.querySelector('#modal')?.close();
          const skipTip = out.skipped?.length ? `（跳过 ${out.skipped.length} 个未匹配项）` : '';
          toast(`已导入「${out.pack_name}」${out.imported?.length || 0} 个 Mod${skipTip}`);
          await onReload();
        } catch (err) {
          statusEl.textContent = err.message;
          toast(err.message);
        } finally {
          btn.disabled = false;
        }
      };
    };

    host.querySelectorAll('[data-preset-load]').forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const out = await api(`/pack/presets/${btn.dataset.presetLoad}/load`, { method: 'POST' });
          toast(out.last || '已切换整合包方案');
          await onReload();
        } catch (err) {
          toast(err.message);
        } finally {
          btn.disabled = false;
        }
      };
    });

    host.querySelectorAll('[data-preset-del]').forEach((btn) => {
      btn.onclick = () => {
        const preset = items.find(p => String(p.id) === btn.dataset.presetDel);
        confirmAction(
          '删除方案',
          `确定删除「${esc(preset.name)}」吗？删除后无法恢复，当前草稿不受影响。`,
          () => api(`/pack/presets/${preset.id}`, { method: 'DELETE' }),
          async () => {
            toast('方案已删除');
            await paint();
          },
        );
      };
    });
  }

  await paint();
}
