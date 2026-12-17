import { item } from '../shared/items.js';
import { bindModelDirectory } from './model-directory.js';

const escape = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);

const responsePath = 'choices.0.message.content';
const streamPath = 'choices.0.delta.content';

function formMarkup(cfg, admin, providers, saved) {
  const personal = cfg.has_personal || cfg.source === 'personal';
  const own = admin || personal;
  const canReset = admin ? cfg.source === 'local' : personal;
  const source = admin ? ({local:'本机设置', env:'环境变量', none:'社区设置'})[cfg.source] : personal ? '个人设置' : '社区默认';
  const current = cfg.enabled ? cfg.model : cfg.model ? '已停用' : '未配置';
  const url = (own && cfg.url) || providers[0].url;
  const preset = providers.find(p => p.url === url);
  const model = (own && cfg.model) || preset?.models[0]?.id || '';
  const images = own && cfg.model ? cfg.supports_images : preset?.models[0]?.images;
  const enabled = (admin ? cfg.source === 'none' : !personal) || cfg.enabled;
  const extra = own && cfg.extra_body && Object.keys(cfg.extra_body).length ? JSON.stringify(cfg.extra_body, null, 2) : '';
  const id = admin ? 'ai-text-' : 'personal-text-';
  return `<form class="model-form ${admin ? 'ai-channel panel' : ''}" ${admin ? 'data-ai-form' : 'data-personal-form'}="text" autocomplete="off" method="post">
    <fieldset>
      <div class="model-state">
        <span class="model-mode">${escape(source)} · ${escape(current)}</span>
        <label class="model-switch"><input type="checkbox" name="enabled" ${enabled ? 'checked' : ''}>启用模型</label>
      </div>
      <div class="model-row">
        <div>
          <label for="${id}provider">供应商</label>
          <select id="${id}provider" data-model-provider ${admin ? 'data-ai-provider' : ''}>
            ${[...providers, {id:'custom',url:'',name:'自定义接口'}].map(p =>
              `<option value="${escape(p.url)}" ${(preset?.url || '')===p.url?'selected':''}>${escape(p.name)}${saved.has(p.id)?' · 已保存':''}</option>`).join('')}
          </select>
        </div>
        <div>
          <label for="${id}key">API Key</label>
          <input type="password" id="${id}key" name="key" maxlength="4096" autocomplete="new-password" spellcheck="false">
        </div>
      </div>
      <section class="model-directory" data-directory aria-label="供应商模型目录">
        <div class="directory-toolbar">
          <input type="search" aria-label="搜索模型" placeholder="搜索模型" maxlength="160" spellcheck="false">
          <button type="button" class="ghost" data-refresh-models>刷新列表</button>
        </div>
        <div class="directory-heading"><strong>模型列表</strong><span data-model-count></span></div>
        <div data-model-list role="group" aria-label="选择模型"></div>
        <small data-catalog-note role="status"></small>
      </section>
      <div>
        <label for="${id}model">模型 ID</label>
        <input id="${id}model" name="model" value="${escape(model)}" maxlength="160" spellcheck="false" placeholder="从列表选择或手动输入模型 ID">
      </div>
      <div class="model-images">
        <label class="model-switch"><input type="checkbox" name="supports_images" aria-describedby="${id}image-note" ${images?'checked':''}>支持图片和视频画面</label>
        <small id="${id}image-note" data-image-note></small>
      </div>
      <details class="model-endpoint" data-model-advanced ${preset?'':'open'}>
        <summary>接口与高级参数 <span data-endpoint-host></span></summary>
        <div class="model-row">
          <div>
            <label for="${id}auth">鉴权方式</label>
            <select id="${id}auth" name="auth_type">
              <option value="bearer">Bearer Token</option>
              <option value="x-api-key" ${own && cfg.auth_type==='x-api-key'?'selected':''}>X-API-Key</option>
            </select>
          </div>
          <div>
            <label for="${id}url">请求地址</label>
            <input type="url" id="${id}url" name="url" pattern="https://.+" title="请输入支持平台的完整 HTTPS 地址" value="${escape(url)}" maxlength="500" spellcheck="false" placeholder="https://…/chat/completions">
          </div>
        </div>
        <label for="${id}extra">额外请求参数 · JSON</label>
        <textarea rows="3" id="${id}extra" name="extra_body" maxlength="8192" spellcheck="false" placeholder='{"temperature": 0.6}'>${escape(extra)}</textarea>
        <small>只填生成参数。不要填写密钥、消息或工具定义。</small>
        <div class="model-paths">
          <div>
            <label for="${id}response">响应正文路径</label>
            <input id="${id}response" name="response_path" maxlength="256" spellcheck="false" value="${escape(own && cfg.response_path || responsePath)}">
          </div>
          <div>
            <label for="${id}stream">流式增量路径</label>
            <input id="${id}stream" name="stream_path" maxlength="256" spellcheck="false" value="${escape(own && cfg.stream_path || streamPath)}">
          </div>
        </div>
        <small>用点分隔字段名和数组下标，首项下标为 0。</small>
      </details>
    </fieldset>
    <div class="model-actions">
      <button type="submit" class="primary">保存设置</button>
      <button class="ghost" type="button" data-model-test ${admin?'data-ai-test':''}>测试连接</button>
      ${canReset ? `<button class="ghost" type="button" data-model-reset ${admin?'data-ai-reset':''}>恢复默认</button>` : ''}
    </div>
    <small data-test-note>测试会调用已保存的模型，可能产生费用。</small>
    <p role="status" aria-live="polite" data-model-message></p>
    ${canReset ? `<div class="model-reset-confirm" data-reset-prompt hidden>
      <p>${admin?'删除所有本机供应商配置和密钥，恢复环境变量中的设置？':'删除所有个人供应商配置和密钥，恢复社区默认设置？'}</p>
      <button type="button" data-confirm-reset>确认恢复</button>
      <button type="button" class="ghost" data-cancel-reset>取消</button>
    </div>` : ''}
    <button type="button" class="ghost" data-forget hidden>删除此供应商配置</button>
    <div class="model-reset-confirm" data-forget-prompt hidden>
      <p>删除所选供应商的配置和密钥？当前使用的模型将保持不变。</p>
      <button type="button" data-confirm-forget>确认删除</button>
      <button type="button" class="ghost" data-cancel-forget>取消</button>
    </div>
  </form>`;
}

function readExtraBody(value) {
  if (!value.trim()) return {};
  let body;
  try { body = JSON.parse(value); }
  catch { throw new Error('额外请求参数的 JSON 格式有误。'); }
  if (!body || typeof body !== 'object' || Array.isArray(body))
    throw new Error('额外请求参数须为 JSON 对象。');
  if (['model','messages','stream','tools','tool_choice','functions','function_call'].some(key => Object.hasOwn(body,key)))
    throw new Error('模型、消息、流式开关和工具由应用管理，请删除对应字段。');
  return body;
}

// The player and admin surfaces use the same protocol with different credential scopes.
export function mountModelForm(host, {api, config, admin=false, onUpdate}) {
  const path = admin ? '/admin/ai/text' : '/me/ai/text';
  const base = admin ? '/admin/ai/providers' : '/me/ai/providers';
  async function load(cfg, message='', keepAdvanced=false) {
    host.textContent = '正在读取供应商与模型…';
    let catalog;
    try { catalog = await api(base, {method:'GET'}); }
    catch (err) {
      host.textContent = err.message;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = '重新加载';
      retry.onclick = () => load(cfg, message, keepAdvanced);
      host.append(retry);
      return;
    }
    if (!host.isConnected) return;
    const {providers} = catalog;
    const at = url => providers.find(p => p.url === url);
    const slot = url => at(url)?.id || 'custom';
    const saved = new Map(catalog.saved.map(row => [slot(row.url), row]));
    const active = (admin ? cfg.source !== 'none' : cfg.has_personal) ? cfg : null;
    if (active?.url) saved.set(slot(active.url), active);
    host.innerHTML = formMarkup(cfg, admin, providers, saved);
    const form = host.querySelector('form');
    const fields = form.elements;
    const provider = form.querySelector('[data-model-provider]');
    const test = form.querySelector('[data-model-test]');
    const advanced = form.querySelector('[data-model-advanced]');
    const output = form.querySelector('[data-model-message]');
    const forget = form.querySelector('[data-forget]');
    const forgetPrompt = form.querySelector('[data-forget-prompt]');
    const resetDirectory = bindModelDirectory(form, {api, base, saved});
    const hasKey = !!active?.has_key;
    let dirty = false;

    function tell(message, error=false) {
      output.classList.toggle('error', error);
      output.textContent = message;
    }
    function sync() {
      const url = fields.url.value.trim();
      const profile = saved.get(slot(url));
      const reuse = profile?.has_key && profile.url === url;
      fields.key.placeholder = reuse ? '密钥已保存，留空保留' : '请输入此供应商的密钥';
      fields.key.required = !reuse && (fields.enabled.checked || hasKey);
      fields.model.required = fields.url.required = fields.enabled.checked;
      forget.hidden = !profile || profile === active || profile.url !== url;
      try { form.querySelector('[data-endpoint-host]').textContent = new URL(url).host; }
      catch { form.querySelector('[data-endpoint-host]').textContent = ''; }
      form.querySelector('[data-image-note]').textContent = fields.supports_images.checked
        ? '视频只发送选中的一帧。' : '关闭后将无法发送图片或视频截图。';
      test.disabled = dirty || !cfg.enabled || !hasKey;
    }
    function markDirty() {
      dirty = true;
      sync();
      tell('有未保存的修改，保存后可测试连接。');
    }
    function busy(value) {
      form.setAttribute('aria-busy', String(value));
      form.querySelectorAll('fieldset,.model-actions button,[data-forget],.model-reset-confirm button').forEach(el => el.disabled = value);
      if (!value) sync();
    }
    function changed(next, message) {
      fields.key.value = '';
      onUpdate?.('text', next);
      if (!host.isConnected) return;
      load(next, message, advanced.open);
    }

    provider.onchange = () => {
      const preset = at(provider.value);
      const profile = saved.get(slot(provider.value));
      const first = preset?.models[0];
      fields.key.value = '';
      fields.url.value = profile?.url || provider.value;
      fields.model.value = profile?.model || first?.id || '';
      fields.enabled.checked = profile?.enabled ?? true;
      fields.auth_type.value = profile?.auth_type || 'bearer';
      fields.supports_images.checked = profile?.supports_images ?? !!first?.images;
      fields.extra_body.value = Object.keys(profile?.extra_body || {}).length ? JSON.stringify(profile.extra_body, null, 2) : '';
      fields.response_path.value = profile?.response_path || responsePath;
      fields.stream_path.value = profile?.stream_path || streamPath;
      forgetPrompt.hidden = true;
      if (reset) form.querySelector('[data-reset-prompt]').hidden = true;
      resetDirectory(preset);
      if (!preset) {
        advanced.open = true;
        fields.url.focus();
        fields.url.select();
      }
      if (profile && profile === active) {
        dirty = false;
        sync();
        tell('');
      } else markDirty();
    };
    fields.url.oninput = () => {
      const preset = at(fields.url.value.trim());
      provider.value = preset?.url || '';
      fields.key.value = '';
      forgetPrompt.hidden = true;
      resetDirectory(preset);
    };
    fields.url.oninvalid = () => { advanced.open = true; };
    form.oninput = markDirty;
    form.onsubmit = async event => {
      event.preventDefault();
      let extra_body;
      try { extra_body = readExtraBody(fields.extra_body.value); }
      catch (err) {
        advanced.open = true;
        tell(err.message, true);
        fields.extra_body.focus();
        return;
      }
      const payload = {
        url: fields.url.value.trim(), model: fields.model.value.trim(),
        key: fields.key.value.trim(), enabled: fields.enabled.checked,
        supports_images: fields.supports_images.checked,
        auth_type: fields.auth_type.value, extra_body,
        response_path: fields.response_path.value.trim() || responsePath,
        stream_path: fields.stream_path.value.trim() || streamPath,
      };
      busy(true);
      tell('正在保存设置…');
      try {
        const next = await api(path, {method:'POST', body:payload});
        changed(next, payload.enabled ? '已保存，可测试连接。' : '已停用模型。');
      } catch (err) {
        busy(false);
        tell(err.message, true);
      }
    };
    test.onclick = async () => {
      busy(true);
      tell(cfg.supports_images ? '正在测试对话与识图…' : '正在测试对话…');
      try {
        const reply = await api(path+'/test', {method:'POST'});
        tell(reply.message || '测试通过。');
      } catch (err) { tell(err.message, true); }
      finally { busy(false); }
    };
    const reset = form.querySelector('[data-model-reset]');
    forget.onclick = () => {
      if (reset) form.querySelector('[data-reset-prompt]').hidden = true;
      forgetPrompt.hidden = false;
      form.querySelector('[data-confirm-forget]').focus();
    };
    form.querySelector('[data-cancel-forget]').onclick = () => {
      forgetPrompt.hidden = true;
      forget.focus();
    };
    form.querySelector('[data-confirm-forget]').onclick = async () => {
      busy(true);
      try {
        await api(base + '/' + slot(fields.url.value.trim()), {method:'DELETE'});
        load(cfg, '已删除所选供应商的配置和密钥。');
      } catch (err) { busy(false); tell(err.message, true); }
    };
    if (reset) {
      const prompt = form.querySelector('[data-reset-prompt]');
      reset.onclick = () => {
        forgetPrompt.hidden = true;
        prompt.hidden = false;
        form.querySelector('[data-confirm-reset]').focus();
      };
      form.querySelector('[data-cancel-reset]').onclick = () => {
        prompt.hidden = true;
        reset.focus();
      };
      form.querySelector('[data-confirm-reset]').onclick = async () => {
        busy(true);
        tell('正在恢复默认设置…');
        try { changed(await api(path, {method:'DELETE'}), '已恢复默认设置。'); }
        catch (err) { busy(false); tell(err.message, true); }
      };
    }
    resetDirectory(at(provider.value));
    if (keepAdvanced) advanced.open = true;
    sync();
    tell(message);
  }
  load(config.text);
}

export function openPersonalSettings({api, config, onUpdate, returnFocus}) {
  const dialog = document.createElement('dialog');
  dialog.id = 'personal-model-dialog';
  dialog.className = 'personal-models';
  dialog.setAttribute('aria-labelledby', 'my-model-title');
  dialog.innerHTML = `<header class="modal-head">
    <h2 id="my-model-title">${item('settings',23)}模型设置</h2>
    <button type="button" data-close aria-label="关闭">×</button>
  </header><div class="model-form-host"></div>`;
  document.body.appendChild(dialog);
  mountModelForm(dialog.querySelector('.model-form-host'), {api, config, onUpdate});
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  dialog.addEventListener('close', () => {
    const key = dialog.querySelector('input[type=password]');
    if (key) key.value = '';
    dialog.remove();
    if (returnFocus?.isConnected) returnFocus.focus();
  }, {once:true});
  dialog.showModal();
}
