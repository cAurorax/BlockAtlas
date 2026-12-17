import { item } from '../shared/items.js';

const validIP = value => {
  const parts = value.split('.');
  return parts.length === 4 && parts.every(n => /^(0|[1-9]\d?\d?)$/.test(n) && Number(n) <= 255)
    && Number(parts[0]) > 0 && parts[0] !== '127' && Number(parts[0]) < 224;
};

export async function coopView({ api, esc, toast, openModal }) {
  const target = document.querySelector('#content');
  if (!target) return;
  target.innerHTML = `<section class="coop-page" id="coop-page">
    <div class="page-head"><h1>${item('coop',30)}联机大厅</h1>
      <button class="small ghost" data-refresh>刷新状态</button>
    </div>
    <section class="coop-card radmin-card">
      <div class="coop-card-head">
        <h2>${item('signal',24)} Radmin VPN</h2>
        <span class="coop-badge" data-status aria-live="polite">正在检测…</span>
        <div class="coop-actions">
          <button data-vpn-start hidden>启动虚拟局域网</button>
          <button data-vpn-stop class="ghost" hidden>停止虚拟局域网</button>
          <button data-open class="ghost" hidden>打开 Radmin</button>
          <button data-download hidden>下载 Radmin VPN ↗</button>
        </div>
      </div>
      <p class="coop-sub" data-hint>异地联机需要加入同一个 Radmin 网络。同一局域网内可以直接连接。</p>
      <p class="coop-warn" data-error role="alert" hidden></p>
    </section>
    <div class="coop-entries">
      <button class="coop-entry active" data-role="host" aria-pressed="true">
        ${item('worlds',36)}<span><b>我是房主</b><small>开放单人世界，邀请好友</small></span>
      </button>
      <button class="coop-entry" data-role="member" aria-pressed="false">
        ${item('coop',36)}<span><b>我是成员</b><small>在游戏中加入好友的世界</small></span>
      </button>
    </div>
    <div class="coop-grid" data-panel="host">
      <section class="coop-card">
        <h2>${item('help',22)} 在游戏里开放世界</h2>
        <ol class="coop-steps">
          <li>启动 Minecraft，进入想一起玩的单人世界。</li>
          <li>按 <kbd>Esc</kbd>，选择「对局域网开放」，设置玩法并确认。</li>
          <li>填入游戏聊天栏显示的端口，分享邀请地址。</li>
        </ol>
        <p class="coop-sub">联机期间请留在世界中。保存并退出世界后，本次联机结束。</p>
      </section>
      <section class="coop-card invite-card">
        <h2>${item('friends',22)} 邀请好友</h2>
        <div class="coop-form">
          <label>网络<select data-mode><option value="radmin">Radmin 虚拟局域网</option><option value="lan">本地局域网</option></select></label>
          <label>游戏显示的端口<input type="number" data-port required min="1" max="65535" placeholder="例如 51234"></label>
          <label class="coop-ip">房主 IPv4 地址<input data-address list="coop-ips" autocomplete="off" placeholder="填写或选择本机 IP"><datalist id="coop-ips"></datalist></label>
        </div>
        <div class="coop-address"><span>邀请地址</span><b data-invite-address></b></div>
        <div class="coop-actions">
          <button data-copy disabled>复制邀请地址</button>
          <button data-send disabled class="ghost">发送给好友 / 群聊</button>
        </div>
      </section>
    </div>
    <div class="coop-grid" data-panel="member" hidden>
      <section class="coop-card join-card">
        <h2>${item('coop',22)} 加入局域网世界</h2>
        <ol class="coop-steps">
          <li>和房主连接同一个 Radmin 网络或本地局域网。</li>
          <li>在好友或群聊的联机邀请中复制完整地址。</li>
          <li>启动 Minecraft，选择「多人游戏 → 直接连接」，粘贴地址并加入。</li>
        </ol>
      </section>
      <section class="coop-card">
        <h2>${item('help',22)} 找不到好友的世界？</h2>
        <p class="coop-sub">列表没有自动发现世界时，可以直接连接。请确认房主还在世界中，双方游戏和 Mod 版本匹配。</p>
        <p class="coop-sub">每次重新开放世界，端口都可能变化。请使用房主最新分享的地址。</p>
      </section>
    </div>
  </section>`;
  const page = target.querySelector('#coop-page');
  const q = sel => page.querySelector(sel);
  const ip = q('[data-address]'), port = q('[data-port]'), mode = q('[data-mode]');
  let status = null, busy = false, invitation = '';
  const overrides = new Map();

  const updateInvite = () => {
    const address = ip.value.trim();
    const usable = validIP(address) && port.checkValidity() && /^\d+$/.test(port.value);
    invitation = usable ? address + ':' + Number(port.value) : '';
    q('[data-invite-address]').textContent = invitation || (address && !validIP(address) ? '请填写可用的 IPv4 地址' : '等待填写地址和端口');
    q('[data-copy]').disabled = q('[data-send]').disabled = !invitation;
  };
  const selectNetwork = () => {
    const addresses = mode.value === 'lan' ? status?.lan_addresses || [] : [status?.radmin.address].filter(Boolean);
    q('#coop-ips').innerHTML = addresses.map(a => `<option value="${esc(a)}"></option>`).join('');
    ip.value = overrides.get(mode.value) ?? addresses[0] ?? '';
    updateInvite();
  };
  ip.oninput = () => { overrides.set(mode.value, ip.value); updateInvite(); };
  port.oninput = updateInvite;
  mode.onchange = selectNetwork;

  for (const button of page.querySelectorAll('[data-role]')) {
    button.onclick = () => {
      for (const option of page.querySelectorAll('[data-role]')) {
        const active = option === button;
        option.classList.toggle('active', active);
        option.setAttribute('aria-pressed', String(active));
        q('[data-panel="' + option.dataset.role + '"]').hidden = !active;
      }
    };
  }

  function display(next) {
    const radmin = next.radmin;
    if (!status && !radmin.installed && !overrides.size) mode.value = 'lan';
    if (status?.radmin.state === 'running' && radmin.state !== 'running') overrides.delete('radmin');
    status = next;
    const running = radmin.state === 'running';
    const badge = q('[data-status]');
    badge.textContent = !radmin.supported ? '仅支持 Windows' : !radmin.installed ? '未检测到安装'
      : running ? (radmin.address || '服务运行中 · 未检测到虚拟 IP')
      : radmin.state === 'stopped' ? '已停止' : '正在切换';
    badge.classList.toggle('ok', !!radmin.address);
    q('[data-vpn-start]').hidden = !radmin.installed || radmin.state !== 'stopped';
    q('[data-vpn-stop]').hidden = !running;
    q('[data-open]').hidden = !radmin.can_open;
    q('[data-download]').hidden = radmin.installed || !radmin.supported;
    q('[data-hint]').textContent = running
      ? '房主在 Radmin 中创建网络，成员加入同一网络。虚拟 IP 只表示本机网卡状态。'
      : '异地联机需要加入同一个 Radmin 网络。同一局域网内可以直接连接。';
    selectNetwork();
  }

  async function refresh(action = '') {
    if (busy || !page.isConnected) return;
    busy = true;
    const buttons = page.querySelectorAll('.radmin-card button, [data-refresh]');
    buttons.forEach(b => { b.disabled = true; });
    const warning = q('[data-error]');
    warning.hidden = true;
    try {
      const result = action
        ? await api('/coop/radmin/' + action, {method:'POST', body:{}})
        : await api('/coop/status');
      if (!page.isConnected) return;
      if (JSON.stringify(status) !== JSON.stringify(result)) display(result);
      if (action === 'stop') toast('虚拟局域网已停止');
      if (action === 'start') toast('Radmin 服务已启动，请确认已加入网络');
    } catch (error) {
      if (!status) q('[data-status]').textContent = '未能检测';
      warning.textContent = error.message;
      warning.hidden = false;
    } finally {
      busy = false;
      buttons.forEach(b => { b.disabled = false; });
    }
  }
  q('[data-download]').onclick = () => window.open(status.radmin.download_url, '_blank', 'noopener');
  q('[data-open]').onclick = () => refresh('open');
  q('[data-vpn-start]').onclick = () => refresh('start');
  q('[data-vpn-stop]').onclick = () => {
    const {modal} = openModal('停止虚拟局域网？', `
      <p>本机通过 Radmin 的所有连接都会中断。Minecraft 会继续运行，本地局域网仍可访问已开放的世界。</p>
      <div class="coop-actions"><button data-confirm-stop>停止虚拟局域网</button>
      <button class="ghost" data-cancel-stop>取消</button></div>`);
    modal.querySelector('[data-confirm-stop]').onclick = () => { modal.close(); refresh('stop'); };
    modal.querySelector('[data-cancel-stop]').onclick = () => modal.close();
  };
  q('[data-refresh]').onclick = async () => { await refresh(); if (q('[data-error]').hidden) toast('联机状态已刷新'); };
  q('[data-copy]').onclick = async () => {
    try { await navigator.clipboard.writeText(invitation); toast('邀请地址已复制'); }
    catch { toast('复制失败，请手动复制'); }
  };
  q('[data-send]').onclick = async () => {
    const address = invitation;
    if (!address) return;
    try {
      const [friends, rooms] = await Promise.all([api('/friends'), api('/rooms').catch(() => [])]);
      if (!page.isConnected || address !== invitation) return;
      const recipients = [
        ...friends.filter(f => f.status === 'accepted').map(f => ['chat', f.other_id, f.nickname]),
        ...rooms.map(r => ['rooms', r.id, r.name]),
      ];
      const rows = recipients.map(([type,,name],i) => `<button class="small ghost" data-recipient="${i}">${type === 'chat' ? '好友' : '群聊'} · ${esc(name)}</button>`).join('');
      const {modal} = openModal('发送联机邀请', `<p><code>${esc(address)}</code></p>
        <div class="share-list">${rows || '暂无可邀请的好友或群聊'}</div>`);
      for (const button of modal.querySelectorAll('[data-recipient]')) {
        button.onclick = async () => {
          const [type,id] = recipients[Number(button.dataset.recipient)];
          button.disabled = true;
          try {
            await api('/' + type + '/' + id + '/invite', {method:'POST',body:{address,note:'在 Minecraft 多人游戏中选择「直接连接」并粘贴地址。'}});
            if (button.isConnected) modal.close();
            toast('邀请已发送');
          } catch (error) { button.disabled = false; toast(error.message); }
        };
      }
    } catch (error) { toast(error.message); }
  };

  await refresh();
  const timer = setInterval(() => {
    if (!page.isConnected) return clearInterval(timer);
    if (document.hidden || !q('[data-error]').hidden || page.querySelector('input:focus,select:focus')) return;
    refresh();
  }, 5000);
}
