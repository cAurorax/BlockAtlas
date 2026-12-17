// Panel renders use the latest poll snapshot. Keep the directory input
// and status controls mounted across polls to preserve focus and listeners.
import {item as sprite} from '../shared/items.js';
import {esc} from './launch-fields.js';

export function downloadActive(task) {
  return ["running", "paused", "cancelling"].includes(task?.status);
}

export function setText(host, selector, value) {
  const node = host.querySelector(selector);
  if (node && node.textContent !== String(value)) node.textContent = String(value);
}

function installBadge(st, task) {
  const map = {
    ready: ["ok", "可启动"],
    not_installed: ["bad", "未安装"],
    loader_missing: ["warn", "缺加载器"],
  };
  const [tone, text] = downloadActive(task)
    ? ["warn", {running: "安装中", paused: "已暂停", cancelling: "取消中"}[task.status]]
    : map[st.state] || ["warn", "未知"];
  return `<span class="launch-badge ${tone}">${esc(text)}</span>`;
}

export function installMarkup(st) {
  return `<div class="launch-install-strip">
    <div class="launch-callout-row">
      <span class="launch-callout-text" id="lv-install-title"></span>
      <div class="launch-install-tools">
        <button type="button" class="small ghost" data-game-path aria-controls="lv-directory" aria-expanded="false">${sprite('files',18)}安装目录</button>
        <button type="button" class="small ghost" id="lv-reinstall">重装</button>
        <button type="button" class="small" id="lv-install">安装游戏本体</button>
        <button type="button" class="small" id="lv-install-pause">暂停</button>
        <button type="button" class="small" id="lv-install-resume">继续下载</button>
        <button type="button" class="small ghost" id="lv-install-cancel">取消下载</button>
      </div>
    </div>
    <div id="lv-install-progress" hidden>
      <div class="launch-install-bar" role="progressbar" aria-label="安装进度" aria-valuemin="0" aria-valuemax="100"><i id="lv-install-fill"></i></div>
      <p class="launch-install-line"><span id="lv-install-stage"></span><span id="lv-install-percent"></span></p>
      <p class="launch-install-detail" id="lv-install-detail"></p>
    </div>
    <form id="lv-directory">
      <label for="lv-install-directory">下载目录</label>
      <input id="lv-install-directory" value="${esc(st.install_dir || '')}" maxlength="500" spellcheck="false" placeholder="输入完整目录路径">
      <button type="button" class="small ghost" id="lv-install-pick">${sprite("files",18)}选择目录</button>
      <button type="submit" class="small" id="lv-apply-dir" hidden>应用目录</button>
      <button type="button" class="small ghost" id="lv-default-dir">恢复默认</button>
      <small>文件保存在该目录的 .minecraft 下，切换目录不会移动原文件。</small>
    </form>
  </div>`;
}

export function renderInstall(root, st, status, updatingInstall) {
  const slot = root.querySelector("#lv-install-slot");
  const task = status.install || {};
  const active = downloadActive(task), ready = Boolean(st.launchable);
  const badge = root.querySelector("#lv-state-badge");
  const badgeKey = st.state + task.status;
  if (badge.dataset.state !== badgeKey) {
    badge.dataset.state = badgeKey;
    badge.innerHTML = installBadge(st, task);
  }
  const frozen = Boolean(status.running) || updatingInstall || status?.sync?.status === "running";
  const show = (selector, visible) => {
    const button = slot.querySelector(selector);
    button.hidden = !visible;
    button.disabled = updatingInstall || (frozen && selector !== "[data-game-path]");
  };
  show("[data-game-path]", ready && !active);
  show("#lv-reinstall", ready && !active);
  show("#lv-install", !ready && !active);
  show("#lv-install-pause", task.status === "running");
  show("#lv-install-resume", task.status === "paused");
  show("#lv-install-cancel", active && task.status !== "cancelling");
  slot.querySelector(".launch-install-strip").classList.toggle("is-ready", ready && !active && task.status !== "failed");
  const title = ready && !active
    ? (task.status === "success" ? "安装完成 100%" : "游戏已安装") + " · " + (st.launch_version || "Minecraft")
    : `Minecraft ${st.minecraft} + Fabric + Java · 优先使用 BMCLAPI 国内镜像`;
  setText(slot, "#lv-install-title", title);

  const form = slot.querySelector("#lv-directory");
  const path = slot.querySelector("#lv-install-directory");
  form.hidden = active || (ready && slot.querySelector("[data-game-path]").getAttribute("aria-expanded") !== "true");
  for (const control of form.elements) control.disabled = frozen || active;
  if (form.dataset.saved !== st.install_dir) {
    path.value = form.dataset.saved = st.install_dir || "";
    form.querySelector("#lv-apply-dir").hidden = true;
  }
  const wrap = slot.querySelector("#lv-install-progress");
  wrap.hidden = !active && !["failed", "cancelled"].includes(task.status);
  if (wrap.hidden) return;
  const percent = Math.min(100, Math.max(0, Number(task.percent) || 0));
  const labels = { paused: "下载已暂停", cancelling: "正在取消", cancelled: "下载已取消", failed: ready ? "重装失败" : "安装失败" };
  const progress = wrap.querySelector("[role=progressbar]");
  progress.setAttribute("aria-valuenow", String(percent));
  wrap.querySelector("#lv-install-fill").style.setProperty("--installed", percent + "%");
  setText(wrap, "#lv-install-percent", percent + "%");
  setText(wrap, "#lv-install-stage", labels[task.status] || task.stage || "正在准备下载");
  const size = bytes => (bytes / (1024 * 1024)).toFixed(1);
  const amount = active && task.total > 0 ? `已校验 ${size(task.current)} / ${size(task.total)} MB` : "";
  const detail = task.status === "failed" ? task.error || task.detail : task.detail;
  setText(wrap, "#lv-install-detail", [amount, detail].filter(Boolean).join(" · "));
}

function installedRows(snapshot, versionKey) {
  const {items = [], extras = []} = snapshot || {};
  return [
    ...items.filter(item => ["synced", "outdated"].includes(item.status)).map(item => ({
      name: item.title,
      version: item.status === "outdated" ? "版本不一致" : item[versionKey],
    })),
    ...extras.map(item => ({name: item.filename, version: "草稿外文件"})),
  ];
}

export function modSyncMarkup(content) {
  const modRows = installedRows(content?.mod_sync, "version");
  const shaderRows = installedRows(content?.shader_sync, "filename");
  const group = (folder, icon, label, list) => {
    const heading = `<span class="installed-folder-label">${sprite(icon, 24)}
      <b>${label}</b><small>${list.length} 个文件</small></span>`;
    const rows = list.map(x => `<li class="sync-mod-row">
      <strong title="${esc(x.name)}">${esc(x.name)}</strong>
      <small title="${esc(x.version)}">${esc(x.version)}</small>
    </li>`).join("");
    return `<div class="installed-folder">
      ${list.length ? `<details data-installed="${folder}">
        <summary>${heading}</summary>
        <ul class="sync-mod-list">${rows}</ul>
      </details>` : `<div class="installed-folder-empty">${heading}</div>`}
      <button class="small ghost" type="button" data-open-folder="${folder}" aria-label="打开 ${label} 文件夹">${sprite("files",16)}打开文件夹</button>
    </div>`;
  };
  return `<div class="launch-mod-sync">
    <div class="launch-tile-head"><h3>${sprite("bench")}已安装内容</h3>
      <a href="#bench" class="launch-pack-link">管理整合包</a></div>
    <div id="lv-sync-progress" role="status" hidden></div>
    ${group("mods", "mod", "Mod", modRows)}
    ${group("shaderpacks", "shaders", "光影包", shaderRows)}
  </div>`;
}

export function renderStatus(root, status, st, javaPath, bindActions) {
  const host = root.querySelector("#lv-status");
  if (!host) return;
  host.dataset.running = String(Boolean(status?.running));
  // Build the skeleton once, then only patch text nodes.
  if (!host.dataset.built) {
    host.innerHTML = `<div class="launch-tile-head">
        <h3>${sprite("console")}运行状态</h3>
        <div class="launch-actions">
          <button type="button" class="small ghost" id="lv-log-toggle" aria-haspopup="dialog">查看日志</button>
          <button type="button" class="small ghost" id="lv-export">导出</button>
          <button type="button" class="small ghost" id="lv-refresh">刷新</button>
        </div>
      </div>
      <div class="launch-status-grid">
        <div class="kv"><span>版本</span><b id="lv-sv-version"></b></div>
        <div class="kv"><span>本体</span><b id="lv-sv-state"></b></div>
        <div class="kv"><span>Java</span><b id="lv-sv-java"></b></div>
        <div class="kv"><span>进程</span><b id="lv-sv-process"></b></div>
      </div>
      <div class="kv launch-sv-args-line" id="lv-sv-args-row" hidden>
        <span>本次启动</span>
        <b id="lv-sv-args"><span id="lv-current-ram"></span><span id="lv-current-size"></span><span id="lv-current-jvm"></span></b>
      </div>`;
    bindActions(host);
    host.dataset.built = "1";
  }
  const game = status?.game;
  const running = Boolean(status?.running);
  root.querySelector("#lv-beacon-stage")?._setLauncherState?.(
    running ? "running" : st.state === "ready" ? "ready" : "not_installed",
  );
  setText(host, "#lv-sv-version", `${st.minecraft} / ${st.loader} ${st.loader_version}`);
  setText(host, "#lv-sv-state", st.detail || "");
  setText(host, "#lv-sv-java", javaPath);
  const java = host.querySelector("#lv-sv-java");
  if (java.title !== javaPath) java.title = javaPath;
  const processText = running
    ? "运行中"
    : game
      ? `已退出（退出码 ${game.exit_code}）`
      : "未启动";
  const processNode = host.querySelector("#lv-sv-process");
  if (processNode) {
    // Compare before writing: an unchanged innerHTML still triggers a repaint.
    const next = running
      ? `<span class="launch-badge run">运行中 PID ${esc(game.pid)}</span>`
      : esc(processText);
    if (processNode.innerHTML !== next) processNode.innerHTML = next;
  }
  const current = game?.settings;
  host.querySelector("#lv-sv-args-row").hidden = !current;
  if (current) {
    setText(host, "#lv-current-ram", `${current.memory_mb} MB`);
    setText(host, "#lv-current-size", `${current.width}×${current.height}`);
    const count = current.jvm_args?.length || 0;
    setText(host, "#lv-current-jvm", count ? `自定义 JVM ${count} 项` : "");
  }
}
