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

  const render = () => {
    const server = status.server || {};
    const radmin = status.radmin || {};
    const current = session?.session;
    const members = session?.members || [];
    const address = server.address || (radmin.detected ? radmin.address : status.lan_address || '');
    const command = current ? `${address}:${current.port}` : '';
    const localOnly = /^(127\.|localhost)/i.test(address);

    target.innerHTML = `<section class="coop-page" id="coop-page">
      <div class="page-head">
        <div><h1>联机大厅</h1><p>用 Radmin VPN 把异地朋友放进同一个虚拟局域网，再一键开服 / 一键加入。</p></div>
        <button type="button" class="small ghost" data-refresh>刷新状态</button>
      </div>

      <div class="coop-grid">
        <section class="coop-card radmin-card">
          <div class="coop-card-head"><span class="mc-pill">STEP 01 · 虚拟局域网</span>
            <span class="coop-badge ${radmin.detected ? 'ok' : ''}">${radmin.detected ? '已检测到 Radmin' : '未检测到 Radmin'}</span>
          </div>
          <h2>先把大家放进同一个网络</h2>
          <p class="coop-sub">Radmin VPN 免费；安装时需要允许虚拟网卡驱动。所有玩家加入同一个网络后，游戏会把你们当作同一局域网。</p>
          <div class="coop-ip"><span>虚拟 IP</span><b>${esc(radmin.address || '未检测到')}</b></div>
          <div class="coop-actions">
            <button type="button" data-download>下载 Radmin VPN ↗</button>
            <button type="button" class="ghost" data-refresh>重新检测</button>
          </div>
          <ol class="coop-steps">${(radmin.steps || []).map((step) => `<li>${esc(step)}</li>`).join('')}</ol>
        </section>

        <section class="coop-card server-card">
          <div class="coop-card-head"><span class="mc-pill">STEP 02 · 房主开服</span>
            <span class="coop-badge ${server.running ? 'ok' : ''}">${server.running ? '运行中' : '未启动'}</span>
          </div>
          <h2>${server.running ? `服务端已在 ${esc(address)}:${esc(current?.port || 25565)}` : '启动 Fabric 联机服务端'}</h2>
          <p class="coop-sub">服务端会自动下载 Fabric 1.20.1，写入 EULA、白名单和 server.properties。游戏本体与控制接口仍只在本机管理。</p>
          ${localOnly ? '<p class="coop-warn">当前是本机测试地址，好友无法加入。请切换到 Radmin 或局域网模式后再发邀请。</p>' : ''}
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
        </section>

        <section class="coop-card members-card">
          <div class="coop-card-head"><span class="mc-pill">STEP 03 · 成员准备</span>
            <span class="coop-badge">${members.length} 人</span>
          </div>
          <h2>联机成员</h2>
          <p class="coop-sub">加入游戏后会自动标记为 Ready；也可以手动切换状态。</p>
          <div class="coop-members">
            ${members.length ? members.map((m) => `
              <div class="coop-member"><span class="coop-avatar">${esc((m.username || '?').slice(0, 1))}</span>
                <div><b>${esc(m.username)}</b><small>${m.ready ? '已就绪' : '准备中'}</small></div>
                <button type="button" class="small ghost" data-ready="${m.uid}">${m.ready ? '取消' : '就绪'}</button>
              </div>`).join('') : '<p class="coop-empty">还没有成员。开服并用邀请地址加入后会出现在这里。</p>'}
          </div>
        </section>

        <section class="coop-card join-card">
          <div class="coop-card-head"><span class="mc-pill">STEP 04 · 好友加入</span>
            <span class="coop-badge">一键进服</span>
          </div>
          <h2>输入房主地址加入</h2>
          <p class="coop-sub">会启动你的 Minecraft 客户端并直接连到这个地址，自动补齐当前草稿中的 Mod。</p>
          <div class="coop-form">
            <label>服务器地址<input data-join-host value="${esc(address)}" placeholder="26.x.x.x 或 192.168.x.x"></label>
            <label>端口<input data-join-port type="number" min="1024" max="65535" value="${esc(current?.port || 25565)}"></label>
          </div>
          <div class="coop-actions"><button type="button" data-join>▶ 加入游戏</button></div>
        </section>
      </div>
    </section>`;

    const q = (selector) => target.querySelector(selector);
    q('[data-download]').onclick = () => window.open(radmin.download_url || 'https://www.radmin-vpn.com/', '_blank', 'noopener');
    target.querySelectorAll('[data-refresh]').forEach((button) => {
      button.onclick = async () => {
        await api('/coop/radmin/refresh', { method: 'POST' });
        location.reload();
      };
    });
    q('[data-start]').onclick = async () => {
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
    };
    q('[data-stop]').onclick = async () => {
      try {
        await api('/coop/server/stop', { method: 'POST' });
        toast('服务端已停止');
        location.reload();
      } catch (error) { toast(error.message); }
    };
    q('[data-copy]').onclick = async () => {
      try {
        if (localOnly) {
          toast('这是本机测试地址，不能发给好友；请切换 Radmin 或局域网模式');
          return;
        }
        await navigator.clipboard.writeText(command);
        toast('邀请地址已复制');
      } catch { toast('复制失败，请手动复制'); }
    };
    q('[data-send]').onclick = async () => {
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
    };
    target.querySelectorAll('[data-ready]').forEach((button) => {
      button.onclick = async () => {
        const member = members.find((m) => String(m.uid) === button.dataset.ready);
        try {
          await api('/coop/ready', { method: 'POST', body: { ready: !(member && member.ready) } });
          location.reload();
        } catch (error) { toast(error.message); }
      };
    });
    q('[data-join]').onclick = async () => {
      try {
        const result = await api('/coop/join', {
          method: 'POST',
          body: { host: q('[data-join-host]').value.trim(), port: Number(q('[data-join-port]').value) },
        });
        toast(`正在加入 ${result.server}`);
      } catch (error) { toast(error.message); }
    };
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
