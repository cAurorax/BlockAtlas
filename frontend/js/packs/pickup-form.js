// Both the public pickup page and the workbench download from this service only.
export function mountPickup(form, bag, addPreset) {
  form.innerHTML = `
      <label for="code">取包码</label>
      <input id="code" name="code" placeholder="输入取包码或粘贴下载链接" required autocomplete="off"
        maxlength="240" autocapitalize="none" spellcheck="false" aria-describedby="pickup-error">
      ${addPreset ? '<small>添加方案不会覆盖当前草稿。</small>' : ''}
      <div>
        ${addPreset ? '<button type="submit" value="preset">添加到方案</button>' : ''}
        <button type="submit" value="download" class="${addPreset ? 'ghost' : ''}">下载 .mrpack</button>
      </div>
      <p id="pickup-error" role="alert"></p>
      <p role="status"></p>`;
  const input = form.elements.code;
  const buttons = form.querySelectorAll('button');
  const error = form.querySelector('[role=alert]');
  const status = form.querySelector('[role=status]');
  const dialog = form.closest('dialog');

  function showBag(full) {
    bag.src = '/static/vanilla/item/' + (full ? 'bundle_filled' : 'bundle') + '.png';
    if (full && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      bag.animate([{ transform: 'translateY(-10px)' }, { transform: 'scale(1.15)' }, { transform: 'none' }], {
        duration: 360,
      });
    }
  }

  function reset() {
    error.textContent = status.textContent = '';
    input.removeAttribute('aria-invalid');
    if (bag.src.endsWith('bundle_filled.png')) showBag(false);
  }

  function invalid(message) {
    error.textContent = message;
    input.setAttribute('aria-invalid', 'true');
    input.focus();
    input.select();
  }

  input.oninput = reset;
  form.onsubmit = async (event) => {
    event.preventDefault();
    const submit = event.submitter || buttons[0];
    if (submit.disabled) return;
    reset();
    const value = input.value.trim();
    const link = /^(?:https?:\/\/[^/]+)?\/download\/([\w-]+)(?:[?#].*)?$/i.exec(value);
    const code = link ? link[1] : value;
    if (!/^[\w-]+$/.test(code)) return invalid('请输入有效的取包码');
    input.value = code;
    const save = submit.value === 'preset';
    const label = submit.textContent;
    input.readOnly = true;
    buttons.forEach((button) => (button.disabled = true));
    submit.textContent = save ? '正在添加…' : '正在取包…';
    const request = new AbortController();
    const cancel = () => request.abort();
    dialog?.addEventListener('close', cancel, { once: true });
    try {
      if (save) {
        await addPreset(code);
        return;
      }
      const response = await fetch('/download/' + encodeURIComponent(code), { signal: request.signal });
      if (!form.isConnected || (dialog && !dialog.open)) return;
      if (response.status === 404) return invalid('取包码无效或已过期，请检查后重试。');
      if (!response.ok) {
        error.textContent = '下载失败，请稍后重试。';
        return;
      }
      const file = await response.blob();
      if (!form.isConnected || (dialog && !dialog.open)) return;
      const url = URL.createObjectURL(file);
      const download = document.createElement('a');
      download.href = url;
      download.download = 'BlockAtlas.mrpack';
      download.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      status.textContent = '已开始下载 BlockAtlas.mrpack';
      showBag(true);
    } catch (err) {
      if (request.signal.aborted) return;
      if (save && !(err instanceof TypeError)) invalid(err.message);
      else error.textContent = save ? '添加失败，请检查网络后重试。' : '下载失败，请检查网络后重试。';
    } finally {
      dialog?.removeEventListener('close', cancel);
      input.readOnly = false;
      buttons.forEach((button) => (button.disabled = false));
      submit.textContent = label;
    }
  };
  if (dialog) input.focus();
}
