let pollTimer = null;

export async function coopView({ api, esc, toast, openModal, navigate }) {
  const target = document.querySelector('#content');
  if (!target) return;
  if (pollTimer) clearInterval(pollTimer);

  const load = async () => {
    const [status, session] = await Promise.all([
      api('/coop/status'),
      api('/coop/session'),
    ]);
    return { status, session };
  };

  let { status, session } = await load();
  let role = 'host';

  const render = () => {
    const server = status.server || {};
    const radmin = status.radmin || {};
    const current = session?.session;
    const members = session?.members || [];
    const address = server.address || (radmin.detected ? radmin.address : status.lan_address || '');
    const command = current ? `${address}:${current.port}` : '';
    const localOnly = /^(127\.|localhost)/i.test(address);

    const radminCard = `
      <section class="coop-card radmin-card">
        <div class="coop-card-head"><span class="mc-pill">共同准备 · 虚拟局域网</span>
          <span class="coop-badge ${radmin.detected ? 'ok' : ''}">${radmin.detected ? '已检测到 Radmin' : '未检测到 Radmin'}</span>
        </div>
        <h2>先把所有人放进同一个 Radmin 网络</h2>
        <p class="coop-sub">Radmin VPN 免费；安装时需要允许虚拟网卡驱动。房主和好友都加入同一个网络后，游戏会把你们当作同一局域网。</p>
        <div class="coop-ip"><span>本机虚拟 IP</span><b>${esc(radmin.address || '未检测到')}</b></div>
        <div class="coop-actions">
          <button type="button" data-download>下载 Radmin VPN ↗</button>
          <button type="button" class="ghost" data-refresh>重新检测</button>
        </div>
        <ol class="coop-steps">${(radmin.steps || []).map((step) => `<li>${esc(step)}</li>`).join('')}</ol>
      </section>`;

    const serverCard = `
      <section class="coop-card server-card">
        <div class="coop-card-head"><span class="mc-pill">房主 · STEP 01</span>
          <span class="coop-badge ${server.running ? 'ok' : ''}">${server.running ? '运行中' : '未启动'}</span>
        </div>
        <h2>${server.running ? `服务端已在 ${esc(address)}:${esc(current?.port || 25565)}` : '启动 Fabric 联机服务端'}</h2>
        <p class="coop-sub">自动下载 Fabric 1.20.1，写入 EULA、白名单和 server.properties。游戏本体与控制接口仍只在本机管理。</p>
        ${localOnly ? '<p class="coop-warn">当前是本机测试地址，好友无法加入。请切换 Radmin 或局域网模式后再发邀请。</p>' : ''}
        <div class="coop-form">
          <label>网络模式
            <select data-mode ${server.running ? 'disabled' : ''}>
              <option value="radmin" ${server.mode === 'radmin' ? 'selected' : ''}>Radmin 虚拟局域网</option>
              <option value="lan" ${server.mode === 'lan' ? 'selected' : ''}>本地局域网</option>
              <option value="local" ${server.mode === 'local' ? 'selected' : ''}>本机测试 127.0.0.1</option>
            </select>
          </label>
          <label>虚拟 IP（可选，检测不到时手填）
            <input data-address value="${esc(radmin.address || '')}" placeholder="26.x.x.x" ${server.running ? 'disabled' : ''}>
          </label>
          <label>端口<input data-port type="number" min="1024" max="65535" value="${esc(current?.port || 25565)}" ${server.running ? 'disabled' : ''}></label>
          <label>内存 MB<input data-memory type="number" min="1024" max="8192" step="512" value="2048" ${server.running ? 'disabled' : ''}></label>
        </div>
        <div class="coop-actions">
          <button type="button" data-start ${server.running ? 'disabled' : ''}>▶ 开服</button>
          <button type="button" class="ghost" data-stop ${server.running ? '' : 'disabled'}>停止服务端</button>
          <button type="button" class="ghost" data-copy ${command ? '' : 'disabled'}>复制邀请地址</button>
          <button type="button" class="ghost" data-send ${command ? '' : 'disabled'}>发到好友 / 群聊</button>
        </div>
        <pre class="coop-log">${esc(status.logs || '服务端日志会显示在这里')}</pre>
      </section>`;

    const membersCard = `
      <section class="coop-card members-card">
        <div class="coop-card-head"><span class="mc-pill">房主 · STEP 02</span>
          <span class="coop-badge">${members.length} 人</span>
        </div>
        <h2>成员与邀请</h2>
        <p class="coop-sub">开服后把 Radmin 虚拟地址发给好友；好友加入游戏后会自动标记为 Ready。</p>
        <div class="coop-address"><span>当前邀请地址</span><b>${esc(command || '尚未开服')}</b></div>
        <div class="coop-members">
          ${members.length ? members.map((m) => `
            <div class="coop-member"><span class="coop-avatar">${esc((m.username || '?').slice(0, 1))}</span>
              <div><b>${esc(m.username)}</b><small>${m.ready ? '已就绪' : '准备中'}</small></div>
              <button type="button" class="small ghost" data-ready="${m.uid}">${m.ready ? '取消' : '就绪'}</button>
            </div>`).join('') : '<p class="coop-empty">还没有成员。开服并发送邀请后会出现在这里。</p>'}
        </div>
      </section>`;

    const joinCard = `
      <section class="coop-card join-card">
        <div class="coop-card-head"><span class="mc-pill">好友 · STEP 01</span>
          <span class="coop-badge">一键进服</span>
        </div>
        <h2>输入房主地址加入</h2>
        <p class="coop-sub">会启动你的 Minecraft 客户端，并自动追加 <code>--server</code> 参数直连房主世界。</p>
        ${localOnly && command ? '<p class="coop-warn">127.0.0.1 只能连到你自己的电脑。请填房主在 Radmin 里的虚拟 IP，例如 26.x.x.x。</p>' : ''}
        <div class="coop-form">
          <label>服务器地址<input data-join-host value="${esc(localOnly ? '' : address)}" placeholder="26.x.x.x 或 192.168.x.x"></label>
          <label>端口<input data-join-port type="number" min="1024" max="65535" value="${esc(current?.port || 25565)}"></label>
        </div>
        <div class="coop-actions"><button type="button" data-join>▶ 加入游戏</button></div>
      </section>`;

    const friendTip = `
      <section class="coop-card coop-tip">
        <div class="coop-card-head"><span class="mc-pill">好友 · 说明</span>
          <span class="coop-badge">地址从哪里来</span>
        </div>
        <h2>不要填自己的 IP</h2>
        <p class="coop-sub">让房主在「我是房主」入口里点「发到好友 / 群聊」，你会收到类似 <code>26.x.x.x:25565</code> 的地址。</p>
        <div class="coop-address"><span>最近一次会话</span><b>${esc(command || '暂无')}</b></div>
        <ol class="coop-steps">
          <li>安装 Radmin VPN，并加入房主创建的同一个网络</li>
          <li>复制房主发来的虚拟 IP，不要用 127.0.0.1</li>
          <li>点「加入游戏」，客户端会直接进房主世界</li>
        </ol>
      </section>`;

    target.innerHTML = `<section class="coop-page" id="coop-page">
      <div class="page-head">
        <div><h1>联机大厅</h1><p>先选身份：房主负责开服和发邀请，好友负责用 Radmin 虚拟地址加入。</p></div>
        <button type="button" class="small ghost" data-refresh>刷新状态</button>
      </div>

      <div class="coop-entries">
        <button type="button" class="coop-entry ${role === 'host' ? 'active' : ''}" data-role="host">
          <span class="coop-entry-kicker">HOST</span>
          <b>我是房主</b>
          <small>安装 Radmin → 一键开服 → 发邀请 → 看成员</small>
          <span class="coop-entry-arrow">→</span>
        </button>
        <button type="button" class="coop-entry ${role === 'friend' ? 'active' : ''}" data-role="friend">
          <span class="coop-entry-kicker">JOIN</span>
          <b>我是好友</b>
          <small>加入同一 Radmin 网络 → 填虚拟 IP → 一键进服</small>
          <span class="coop-entry-arrow">→</span>
        </button>
      </div>

      <div class="coop-role-panel">
        <div class="coop-grid">
          ${radminCard}
          ${role === 'host' ? serverCard + membersCard : joinCard + friendTip}
        </div>
      </div>
    </section>`;

    const q = (selector) => target.querySelector(selector);
    const bind = (selector, handler) => {
      const element = q(selector);
      if (element) element.onclick = handler;
    };

    target.querySelectorAll('[data-role]').forEach((button) => {
      button.onclick = () => { role = button.dataset.role; render(); };
    });
    bind('[data-download]', () => window.open(radmin.download_url || 'https://www.radmin-vpn.com/', '_blank', 'noopener'));
    target.querySelectorAll('[data-refresh]').forEach((button) => {
      button.onclick = async () => {
        await api('/coop/radmin/refresh', { method: 'POST' });
        location.reload();
      };
    });
    bind('[data-start]', async () => {
      try {
        const result = await api('/coop/server/start', {
          method: 'POST',
          body: {
            mode: q('[data-mode]').value,
            address: q('[data-address]').value.trim(),
            port: Number(q('[data-port]').value),
            memory_mb: Number(q('[data-memory]').value),
          },
        });
        toast(`服务端已启动：${result.address}:${result.port}`);
        location.reload();
      } catch (error) { toast(error.message); }
    });
    bind('[data-stop]', async () => {
      try {
        await api('/coop/server/stop', { method: 'POST' });
        toast('服务端已停止');
        location.reload();
      } catch (error) { toast(error.message); }
    });
    bind('[data-copy]', async () => {
      try {
        if (localOnly) {
          toast('这是本机测试地址，不能发给好友；请切换 Radmin 或局域网模式');
          return;
        }
        await navigator.clipboard.writeText(command);
        toast('邀请地址已复制');
      } catch { toast('复制失败，请手动复制'); }
    });
    bind('[data-send]', async () => {
      try {
        if (localOnly) {
          toast('127.0.0.1 只能本机测试，好友无法加入；请切换 Radmin 或局域网模式');
          return;
        }
        const [friends, rooms] = await Promise.all([api('/friends'), api('/rooms').catch(() => [])]);
        const accepted = (friends || []).filter((f) => f.status === 'accepted');
        const rows = [
          ...accepted.map((f) => `<button type="button" class="small ghost" data-to="${f.other_id}">发给 ${esc(f.nickname)}</button>`),
          ...(rooms || []).map((r) => `<button type="button" class="small ghost" data-room="${r.id}">发到群聊 ${esc(r.name)}</button>`),
        ];
        openModal('发送联机邀请', rows.length ? `<p class="hint">邀请地址：<code>${esc(command)}</code></p><div class="share-list">${rows.join('')}</div>` : '<p class="hint">还没有好友或群聊。</p>');
        const modal = document.querySelector('#modal');
        modal.querySelectorAll('[data-to]').forEach((button) => {
          button.onclick = async () => {
            await api(`/chat/${button.dataset.to}/invite`, { method: 'POST', body: { address: command, note: 'BlockAtlas 联机大厅' } });
            modal.close(); toast('邀请已发送');
          };
        });
        modal.querySelectorAll('[data-room]').forEach((button) => {
          button.onclick = async () => {
            await api(`/rooms/${button.dataset.room}/invite`, { method: 'POST', body: { address: command, note: 'BlockAtlas 联机大厅' } });
            modal.close(); toast('邀请已发到群聊');
          };
        });
      } catch (error) { toast(error.message); }
    });
    target.querySelectorAll('[data-ready]').forEach((button) => {
      button.onclick = async () => {
        const member = members.find((m) => String(m.uid) === button.dataset.ready);
        try {
          await api('/coop/ready', { method: 'POST', body: { ready: !(member && member.ready) } });
          location.reload();
        } catch (error) { toast(error.message); }
      };
    });
    bind('[data-join]', async () => {
      try {
        const result = await api('/coop/join', {
          method: 'POST',
          body: { host: q('[data-join-host]').value.trim(), port: Number(q('[data-join-port]').value) },
        });
        toast(`正在加入 ${result.server}`);
      } catch (error) { toast(error.message); }
    });
  };

  render();
  pollTimer = setInterval(async () => {
    if (!document.querySelector('#coop-page')) { clearInterval(pollTimer); pollTimer = null; return; }
    try {
      const next = await load();
      if (JSON.stringify(next) !== JSON.stringify({ status, session })) {
        status = next.status; session = next.session; render();
      }
    } catch { /* keep last known state */ }
  }, 4000);
}
