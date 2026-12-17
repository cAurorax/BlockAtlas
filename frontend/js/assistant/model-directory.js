const contextSize = new Intl.NumberFormat('en', {notation:'compact', maximumFractionDigits:1});

// A remote list is a snapshot for this form and credential only. Neither the
// credential nor the list is persisted in browser storage.
export function bindModelDirectory(form, {api, base, saved}) {
  const fields = form.elements;
  const panel = form.querySelector('[data-directory]');
  const search = panel.querySelector('input');
  const list = panel.querySelector('[data-model-list]');
  const refresh = panel.querySelector('[data-refresh-models]');
  const note = panel.querySelector('[data-catalog-note]');
  const count = panel.querySelector('[data-model-count]');
  let provider, remote, local = [], revision = 0, loading = false;

  const models = () => remote || local;
  const selected = () => fields.model.value.trim();
  function highlight() {
    for (const button of list.children)
      button.setAttribute('aria-pressed', String(button.dataset.pickModel === selected()));
  }
  function draw() {
    const query = search.value.trim().toLowerCase();
    const matches = models().filter(m => m.id.toLowerCase().includes(query));
    const source = local[0]?.saved ? '已保存与推荐' : '内置推荐';
    count.textContent = (remote ? (provider.public_list ? '公开目录' : '在线目录') : source)
      + ' · ' + (query ? matches.length + ' / ' : '') + models().length;
    const fragment = document.createDocumentFragment();
    for (const model of matches) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.pickModel = model.id;
      const name = document.createElement('span');
      name.textContent = model.id;
      button.append(name);
      const traits = [];
      if (model.saved) traits.push('已保存');
      if (model.tools != null) traits.push(model.tools ? '可用工具' : '无工具');
      if (model.images != null) traits.push(model.images ? '可识图' : '纯文本');
      if (model.context) {
        traits.push(contextSize.format(model.context) + ' 上下文');
        button.title = '上下文长度 ' + model.context.toLocaleString() + ' tokens';
      }
      if (traits.length) {
        const badge = document.createElement('small');
        badge.textContent = traits.join(' · ');
        badge.classList.toggle('has-vision', model.images);
        button.append(badge);
      }
      fragment.append(button);
    }
    list.replaceChildren(fragment);
    if (!matches.length) list.textContent = '没有匹配项，可在下方直接填写模型 ID。';
    list.scrollTop = 0;
    highlight();
  }
  function idle() {
    loading = false;
    refresh.disabled = false;
    refresh.textContent = '刷新列表';
    list.removeAttribute('aria-busy');
  }
  function reset(next) {
    revision++;
    provider = next;
    remote = null;
    local = provider?.models || [];
    const profile = provider && saved.get(provider.id);
    if (profile?.model && !local.some(m => m.id === profile.model))
      local = [{id:profile.model, images:profile.supports_images, saved:true}, ...local];
    idle();
    panel.hidden = !provider;
    note.classList.remove('error');
    note.textContent = '';
    search.value = '';
    if (!provider) return;
    refresh.title = provider.public_list ? '读取供应商公开目录，无需密钥' : '使用此供应商的密钥获取模型列表';
    draw();
  }
  refresh.onclick = async () => {
    if (loading || !provider) return;
    const request = ++revision;
    loading = true;
    refresh.disabled = true;
    refresh.textContent = '刷新中…';
    list.setAttribute('aria-busy', 'true');
    note.classList.remove('error');
    note.textContent = '正在读取 ' + provider.name + ' 的模型列表…';
    try {
      const body = {auth_type: fields.auth_type.value};
      if (!provider.public_list) body.key = fields.key.value.trim();
      const reply = await api(base + '/' + provider.id + '/models', {method:'POST', body});
      if (request !== revision || !form.isConnected) return;
      remote = reply.models;
      draw();
      note.textContent = '找 Mod 和光影包需要工具调用。模型权限和对话能力以测试结果为准。';
    } catch (error) {
      if (request !== revision || !form.isConnected) return;
      note.classList.add('error');
      note.textContent = error.message + ' 已保留原列表。';
    } finally {
      if (request === revision) idle();
    }
  };
  search.oninput = event => { event.stopPropagation(); draw(); };
  search.onkeydown = event => {
    if (event.key === 'Enter') {
      event.preventDefault();
      list.querySelector('button')?.click();
    }
  };
  list.onclick = event => {
    const button = event.target.closest('[data-pick-model]');
    if (!button) return;
    if (selected() !== button.dataset.pickModel) {
      fields.model.value = button.dataset.pickModel;
      fields.model.dispatchEvent(new Event('input', {bubbles:true}));
    }
  };
  fields.model.oninput = () => {
    const match = models().find(m => m.id === selected()) || local.find(m => m.id === selected());
    fields.supports_images.checked = match?.images === true;
    highlight();
  };
  const invalidate = () => {
    if (loading || remote || note.textContent) reset(provider);
  };
  fields.key.addEventListener('input', invalidate);
  fields.auth_type.addEventListener('change', invalidate);
  return reset;
}
