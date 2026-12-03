// 启动游戏：固定 Minecraft 1.20.1 / Fabric 0.19.4，只暴露启动期可调项
// （内存、窗口大小、窗口标题、Java），设置按用户存库，启动后轮询进程状态。
import { mountVoxelDiorama, bindRangeSliders } from "./voxel-3d.js";
import { avatarUrl } from "./avatars.js";

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );

const formatGb = (value) => `${(Number(value || 0) / 1024).toFixed(1)} GB`;

export async function launchView({ api, toast, userId = 0 }) {
  const root = document.querySelector("#content");
  if (!root) return;

  let boot = null; // /launch/settings payload
  let status = null; // /launch/status payload
  let draft = null; // unsaved form state
  let timer = null;
  let installTimer = null;
  let modSyncTimer = null;
  let modSyncRemoveExtra = false;
  let activeAdvTab = "java";
  let epoch = 0;
  let showLog = false;
  let logOffset = -1; // byte cursor so the log appends instead of re-rendering
  let logLines = 0;
  let logBusy = false;
  let aiBusy = false;
  let shownFailureStamp = sessionStorage.getItem("atlas.launch.failure") || "";
  const LOG_LINE_CAP = 2000;

  // ---- helpers -----------------------------------------------------------

  const state = () => boot?.state || {};
  const settings = () => draft || boot?.settings || {};
  const installBadge = () => {
    const map = {
      ready: ["ok", "可启动"],
      not_installed: ["bad", "未安装"],
      loader_missing: ["warn", "缺加载器"],
    };
    const [tone, text] = map[state().state] || ["warn", "未知"];
    return `<span class="launch-badge ${tone}">${esc(text)}</span>`;
  };

  async function load() {
    const mine = ++epoch;
    const data = await api("/launch/settings");
    if (mine !== epoch || !root.isConnected) return;
    boot = data;
    if (!draft) draft = { ...data.settings };
    if (!draft.java_path) draft.java_path = preferJava(data.java);
    paint();
    await refreshStatus();
    scheduleInstallPoll();
    scheduleModSyncPoll();
  }

  function preferJava(list) {
    const rows = list || [];
    // Prefer the Mojang runtime bundled with this version, then a modern JDK;
    // the version is a preference only, never a hard requirement.
    return (
      (rows.find((row) => row.source === "mojang" && row.major >= 17 && row.major <= 21) ||
        rows.find((row) => row.major >= 17 && row.major <= 21) ||
        rows.find((row) => row.major >= 17) ||
        rows[0] ||
        {}
      ).path || ""
    );
  }

  async function refreshStatus() {
    try {
      status = await api("/launch/status");
    } catch {
      status = null;
    }
    paintStatus();
    paintInstall();
    if (status?.state && boot) boot.state = status.state;
    maybeShowFailure();
    schedule();
  }

  /// A crash is announced once per failure stamp, with two next steps.
  function maybeShowFailure() {
    const failure = status?.failure;
    if (!failure?.path || failure.stamp === shownFailureStamp) return;
    shownFailureStamp = failure.stamp;
    sessionStorage.setItem("atlas.launch.failure", failure.stamp);
    showFailureDialog(failure);
  }

  function showFailureDialog(failure) {
    const dialog = document.createElement("dialog");
    dialog.className = "launch-failure";
    dialog.innerHTML = `<header><h2>游戏启动失败</h2></header>
      <p>游戏进程已退出${failure.exit_code != null ? `（退出码 ${esc(failure.exit_code)}）` : ""}。日志已自动保存到：</p>
      <p class="launch-failure-path"><code>${esc(failure.path || failure.log || "")}</code></p>
      <div class="launch-failure-actions">
        <button type="button" data-open>查看日志</button>
        <button type="button" data-ai>AI 分析</button>
        <button type="button" class="ghost" data-close>关闭</button>
      </div>`;
    document.body.appendChild(dialog);
    const close = () => {
      dialog.close();
      dialog.remove();
    };
    dialog.querySelector("[data-close]").onclick = close;
    dialog.querySelector("[data-open]").onclick = async () => {
      try {
        await api("/launch/logs/reveal", { method: "POST", body: { path: failure.path || "" } });
        close();
      } catch (error) {
        toast(error.message);
      }
    };
    dialog.querySelector("[data-ai]").onclick = () => {
      close();
      switchAdvTab("ai");
      root.querySelector("#lv-ai-card")?.scrollIntoView({ behavior: "smooth", block: "center" });
      analyzeSource({ path: failure.path, label: "上次失败日志" });
    };
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      close();
    });
    dialog.showModal();
  }

  function schedule() {
    clearTimeout(timer);
    const running = Boolean(status?.running);
    const installing = status?.install?.status === "running";
    if (running || installing) timer = setTimeout(refreshStatus, running ? 2000 : 1200);
  }

  /// Poll the install endpoint while an install runs. ``force`` covers the
  /// moment right after POST, when the worker may not have reported yet.
  function scheduleInstallPoll(force = false) {
    clearTimeout(installTimer);
    const running = status?.install?.status === "running";
    if (!running && !force) return;
    installTimer = setTimeout(async () => {
      try {
        const data = await api("/launch/install");
        status = status || {};
        status.install = data.task;
        status.state = data.state;
        if (boot) boot.state = data.state;
      } catch {
        return;
      }
      paintInstall();
      paintStatus();
      if (status.install.status === "running") scheduleInstallPoll();
      else if (status.install.status === "success") {
        toast("游戏本体安装完成");
        refreshStatus();
      }
    }, force ? 400 : 1200);
  }

  // ---- paint -------------------------------------------------------------

  function switchAdvTab(tab) {
    activeAdvTab = tab || "java";
    root.querySelectorAll("[data-adv-tab]").forEach((btn) => {
      const on = btn.dataset.advTab === activeAdvTab;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", String(on));
    });
    root.querySelectorAll("[data-adv-pane]").forEach((pane) => {
      pane.hidden = pane.dataset.advPane !== activeAdvTab;
    });
  }

  function syncScreenPreview() {
    const w = Number(draft?.width || 1280);
    const h = Number(draft?.height || 720);
    const box = root.querySelector("#lv-screen-box");
    const dimLabel = root.querySelector("#lv-screen-dim");
    const ratioLabel = root.querySelector("#lv-screen-ratio");
    if (box) {
      const ratio = Math.max(1.1, Math.min(2.4, w / Math.max(1, h)));
      box.style.setProperty("--aspect", ratio.toFixed(3));
    }
    if (dimLabel) dimLabel.textContent = `${w} × ${h}`;
    if (ratioLabel) {
      const r = w / Math.max(1, h);
      ratioLabel.textContent = Math.abs(r - 16 / 9) < 0.05 ? "16:9 宽屏" : Math.abs(r - 16 / 10) < 0.05 ? "16:10" : "自定义比例";
    }
    root.querySelectorAll("[data-size-preset]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.sizePreset === `${w}x${h}`);
    });
  }

  function paint() {
    const data = settings();
    const version = boot?.pinned || {};
    const limits = boot?.limits || {};
    const recommendation = boot?.recommendation || {};
    root.innerHTML = `<section class="launch-hero">
        <div class="launch-hero-main">
          <div class="launch-hero-top">
            ${installBadge()}
            <div class="launch-pin">
              <span>MC ${esc(version.minecraft)}</span>
              <span>${esc((version.loader || "").toUpperCase())} ${esc(version.loader_version)}</span>
              <span>${esc(boot?.mods?.planning_count ?? 0)} MODS</span>
            </div>
          </div>
          <h1>启动控制台</h1>
          <p class="launch-dock-note" id="lv-dock-note"></p>
          <div class="launch-hero-actions">
            <button type="button" id="lv-toggle">启动游戏</button>
            <button type="button" class="ghost" id="lv-save">保存配置</button>
          </div>
          <div id="lv-install-slot">${installMarkup()}</div>
        </div>
        <div class="launch-beacon-stage" id="lv-beacon-stage" aria-label="3D 信标启动核心"></div>
      </section>

      <div class="launch-bento">
        <section class="launch-card launch-tile-ram">
          ${memoryMarkup(data, recommendation, limits)}
        </section>
        <section class="launch-card launch-tile-display">
          ${windowMarkup(data, limits)}
        </section>
        <section class="launch-card launch-tile-mods">
          <div id="lv-mod-sync-slot">${modSyncMarkup()}</div>
        </section>
        <aside class="launch-card launch-status launch-tile-status" id="lv-status"></aside>
      </div>

      <section class="launch-card launch-advanced">
        <div class="launch-adv-head">
          <div class="launch-adv-tabs" role="tablist" aria-label="高级运行设置">
            <button type="button" role="tab" data-adv-tab="java" aria-selected="true">☕ Java 环境</button>
            <button type="button" role="tab" data-adv-tab="jvm" aria-selected="false">⚙ JVM 参数</button>
            <button type="button" role="tab" data-adv-tab="ai" aria-selected="false">🤖 AI 日志诊断</button>
          </div>
        </div>
        <div class="launch-adv-pane" data-adv-pane="java">
          ${javaMarkup(data, boot?.java || [])}
        </div>
        <div class="launch-adv-pane" data-adv-pane="jvm" hidden>
          ${jvmMarkup()}
        </div>
        <div class="launch-adv-pane" data-adv-pane="ai" hidden>
          <section class="launch-ai" id="lv-ai-card">
            <div class="launch-tile-head">
              <div>
                <h2>AI 日志诊断</h2>
                <p class="launch-sub">挑选启动或崩溃日志，快速定位 Mod 冲突或环境报错。</p>
              </div>
              <div class="launch-ai-bar">
                <button type="button" id="lv-ai-pick">选择日志并分析</button>
                <button type="button" class="small ghost" id="lv-ai-failure" hidden>分析上次失败日志</button>
              </div>
            </div>
            <span class="launch-ai-hint" id="lv-ai-hint"></span>
            <input type="file" id="lv-ai-file" accept=".log,.txt,text/plain" hidden>
            <div class="launch-log launch-ai-log" id="lv-ai-wrap" hidden><pre id="lv-ai-text"></pre></div>
          </section>
        </div>
      </section>`;
    mountVoxelDiorama(root.querySelector("#lv-beacon-stage"), { preset: "launcher" });
    bindInstall();
    bindModSync();
    bind();
    bindAi();
    switchAdvTab(activeAdvTab);
    paintStatus();
  }

  /// 本体未就绪时给出「安装游戏本体」，让新机器也能把功能跑通。
  function installMarkup() {
    const task = status?.install || boot?.install || {};
    const running = task.status === "running";
    const st = state();
    if (st.state === "ready") {
      return `<div class="launch-install-strip is-ready">
        <p class="launch-install-ok">✓ 游戏本体已就绪 · ${esc(st.launch_version || "")}</p>
        <div class="launch-install-tools">
          <span class="launch-path-pill" title="${esc(st.minecraft_dir || "")}">📁 安装目录</span>
          <button type="button" class="small ghost" id="lv-reinstall">重装</button>
        </div>
        <div id="lv-install-progress" hidden></div>
      </div>`;
    }
    const percent = Number(task.percent || 0);
    return `<div class="launch-install-strip">
      <div class="launch-callout-row">
        <span class="launch-callout-text"><b>${esc(st.detail || "游戏本体未就绪")}</b> · 需下载 MC ${esc(st.minecraft || "")} + Fabric + Java（约 500 MB）</span>
        <div class="launch-install-tools">
          <span class="launch-path-pill" title="${esc(st.minecraft_dir || "")}">📁 安装目录</span>
          <button type="button" class="small" id="lv-install" ${running ? "disabled" : ""}>${running ? "安装中…" : "⬇ 安装游戏本体"}</button>
        </div>
      </div>
      <div id="lv-install-progress" ${running ? "" : "hidden"}>
        <div class="launch-install-bar"><i id="lv-install-fill" class="${running ? "is-running" : ""}" style="width:${running ? "" : percent + "%"}"></i></div>
        <p class="launch-install-line"><span id="lv-install-stage"></span><span id="lv-install-percent"></span></p>
        <p class="launch-install-detail" id="lv-install-detail"></p>
      </div>
    </div>`;
  }

  /// Patch the install panel in place. The node skeleton stays put so the
  /// progress animation runs smoothly instead of restarting on every poll.
  function paintInstall() {
    const task = status?.install;
    const slot = root.querySelector("#lv-install-slot");
    if (!task || !slot) return;
    const wantReady = state().state === "ready";
    // Only rebuild when the panel's overall shape changes, not on progress.
    const shape = `${wantReady ? "ready" : "missing"}|${task.status === "running" ? "run" : "idle"}`;
    if (slot.dataset.shape !== shape) {
      slot.dataset.shape = shape;
      slot.innerHTML = installMarkup();
      bindInstall();
    }
    const wrap = root.querySelector("#lv-install-progress");
    const fill = root.querySelector("#lv-install-fill");
    const stage = root.querySelector("#lv-install-stage");
    const percent = root.querySelector("#lv-install-percent");
    const detail = root.querySelector("#lv-install-detail");
    if (wrap) wrap.hidden = task.status !== "running" && task.status !== "failed";
    if (fill) {
      const running = task.status === "running";
      fill.classList.toggle("is-running", running);
      if (!running) fill.style.width = task.status === "success" ? "100%" : "0%";
    }
    if (stage)
      stage.textContent =
        task.status === "failed" ? "安装失败" : task.stage || "";
    if (percent)
      percent.textContent =
        task.status === "running"
          ? `阶段 ${Math.min(Number(task.current || 0) + 1, Number(task.total || 2))}/${task.total || 2}`
          : task.status === "success"
            ? "完成"
            : task.status === "failed"
              ? "失败"
              : "";
    if (detail)
      detail.textContent =
        task.status === "failed" ? task.error || "" : task.detail || "";
    const button = root.querySelector("#lv-install");
    if (button) {
      const running = task.status === "running";
      button.disabled = running;
      const label = running ? "安装中…" : "安装游戏本体";
      if (button.textContent !== label) button.textContent = label;
    }
  }

  function modSyncMarkup() {
    const plan = boot?.mod_sync || {};
    const task = boot?.mod_sync_task || {};
    const running = task.status === "running";
    const items = plan.items || [];
    const extras = plan.extras || [];
    const statusLabel = { synced: "已同步", missing: "待下载", outdated: "需更新", invalid: "无法下载" };
    const pillClass = { synced: "ok", missing: "warn", outdated: "warn", invalid: "bad" };
    const rowsHtml = items.length
      ? items
          .map(
            (item) => `<div class="sync-mod-row" title="${esc(item.filename)}">
              <div><strong>${esc(item.title)}</strong><small>${esc(item.version)}</small></div>
              <span class="sync-pill ${pillClass[item.status] || ""}">${esc(statusLabel[item.status] || item.status)}</span>
            </div>`,
          )
          .join("")
      : '<div class="launch-java-empty">工作台草稿为空，添加 Mod 后即可同步</div>';
    const percent = Number(task.percent || 0);
    return `<div class="launch-mod-sync">
      <div class="launch-tile-head">
        <div>
          <h3>📦 Mod 目录同步</h3>
          <small class="launch-tile-sub">同步当前工作台草稿到运行目录</small>
        </div>
        <span class="launch-path-pill" title="${esc(plan.mods_dir || "")}">📁 mods 目录</span>
      </div>
      <div class="sync-summary-pills">
        <span class="sync-pill">草稿 ${esc(plan.total_selected ?? 0)}</span>
        <span class="sync-pill ok">已同步 ${esc(plan.synced_count ?? 0)}</span>
        ${(plan.missing_count || 0) > 0 ? `<span class="sync-pill warn">待安装 ${esc(plan.missing_count)}</span>` : ""}
        ${extras.length ? `<span class="sync-pill warn">旧文件 ${esc(extras.length)}</span>` : ""}
      </div>
      <div class="sync-mod-list">${rowsHtml}</div>
      <div class="sync-controls">
        <label class="sync-clean-opt mc-switch-row"><span class="mc-switch"><input type="checkbox" id="lv-sync-clean" ${modSyncRemoveExtra ? "checked" : ""}><i></i></span><span>清理不在草稿中的旧 .jar</span></label>
        <button type="button" class="small" id="lv-sync-mods" ${running || !items.length ? "disabled" : ""}>${running ? "同步中…" : plan.in_sync && items.length ? "重新校验 ✓" : "同步 Mod"}</button>
      </div>
      <div id="lv-sync-progress" ${running || task.status === "failed" ? "" : "hidden"}>
        <div class="launch-install-bar"><i id="lv-sync-fill" class="${running ? "is-running" : ""}" style="width:${running ? "" : percent + "%"}"></i></div>
        <p class="launch-install-line"><span id="lv-sync-stage">${esc(task.status === "failed" ? "同步失败" : "同步进度")}</span><span id="lv-sync-percent">${running ? `${task.current || 0}/${task.total || items.length}` : ""}</span></p>
        <p class="launch-install-detail" id="lv-sync-detail">${esc(task.status === "failed" ? task.error || "" : task.detail || "")}</p>
      </div>
    </div>`;
  }

  function paintModSync() {
    const slot = root.querySelector("#lv-mod-sync-slot");
    if (!slot || !boot) return;
    slot.innerHTML = modSyncMarkup();
    bindModSync();
  }

  function bindModSync() {
    const cleanBox = root.querySelector("#lv-sync-clean");
    if (cleanBox) {
      cleanBox.onchange = () => {
        modSyncRemoveExtra = Boolean(cleanBox.checked);
      };
    }
    const btn = root.querySelector("#lv-sync-mods");
    if (btn) {
      btn.onclick = async () => {
        btn.disabled = true;
        btn.textContent = "同步中…";
        try {
          const data = await api("/launch/mods/sync", {
            method: "POST",
            body: { remove_extra: modSyncRemoveExtra },
          });
          boot.mod_sync = data.plan;
          boot.mod_sync_task = data.task;
          paintModSync();
          scheduleModSyncPoll(true);
        } catch (error) {
          toast(error.message);
          paintModSync();
        }
      };
    }
  }

  function scheduleModSyncPoll(force = false) {
    clearTimeout(modSyncTimer);
    const running = boot?.mod_sync_task?.status === "running";
    if (!running && !force) return;
    modSyncTimer = setTimeout(async () => {
      try {
        const data = await api("/launch/mods/plan");
        if (!root.isConnected || !boot) return;
        boot.mod_sync = data.plan;
        boot.mod_sync_task = data.task;
      } catch {
        return;
      }
      paintModSync();
      if (boot.mod_sync_task?.status === "running") {
        scheduleModSyncPoll();
      } else if (boot.mod_sync_task?.status === "success") {
        toast(boot.mod_sync_task.detail || "Mod 已同步到游戏目录");
        const latest = await api("/launch/settings");
        if (root.isConnected) {
          boot = latest;
          paintModSync();
          paintStatus();
        }
      } else if (boot.mod_sync_task?.status === "failed") {
        toast(boot.mod_sync_task.error || "Mod 同步失败");
      }
    }, force ? 350 : 900);
  }

  function bindInstall() {
    const install = root.querySelector("#lv-install");
    if (install)
      install.onclick = async () => {
        install.disabled = true;
        install.textContent = "安装中…";
        try {
          const data = await api("/launch/install", { method: "POST" });
          status = status || {};
          status.install = data.task;
          status.state = data.state;
          paintInstall();
          scheduleInstallPoll();
        } catch (error) {
          toast(error.message);
          install.disabled = false;
          install.textContent = "安装游戏本体";
        }
      };
    const reinstall = root.querySelector("#lv-reinstall");
    if (reinstall)
      reinstall.onclick = async () => {
        reinstall.disabled = true;
        try {
          const data = await api("/launch/install", { method: "POST" });
          status = status || {};
          status.install = data.task;
          status.state = data.state;
          paintInstall();
          scheduleInstallPoll();
        } catch (error) {
          toast(error.message);
          reinstall.disabled = false;
        }
      };
  }
  function memoryTier(mb) {
    const val = Number(mb || 0);
    if (val <= 2048) return ["轻量纯净", "ok"];
    if (val <= 6144) return ["黄金推荐", "ok"];
    if (val <= 10240) return ["大型整合", "warn"];
    return ["光影极限", "warn"];
  }

  function memoryMarkup(data, recommendation, limits) {
    const auto = data.memory_mode === "auto";
    return `<div class="launch-tile-head">
        <div>
          <h3>💾 内存分配</h3>
          <small class="launch-tile-sub">JVM 最大堆 -Xmx</small>
        </div>
        <div class="launch-toggle" role="group" aria-label="内存分配模式">
          <button type="button" data-memory-mode="auto" class="${auto ? "active" : ""}">自动</button>
          <button type="button" data-memory-mode="manual" class="${auto ? "" : "active"}">手动</button>
        </div>
      </div>
      <div id="lv-memory-body"></div>`;
  }

  function memoryBodyMarkup(data, recommendation, limits) {
    const auto = data.memory_mode === "auto";
    const min = limits.memory_min || 1024;
    const max = limits.memory_max || 32768;
    const suggested = Number(recommendation.suggested_mb || 4096);
    if (auto) {
      const [tierText, tierTone] = memoryTier(suggested);
      const pct = Math.max(8, Math.min(100, Math.round((suggested / Math.min(16384, max)) * 100)));
      const chips = (recommendation.reasons || [])
        .slice(0, 3)
        .map((line) => `<span class="launch-chip-mini">${esc(line)}</span>`)
        .join("");
      return `<div class="launch-ram-display">
          <strong id="lv-ram-gb">${esc(formatGb(suggested))}</strong>
          <span class="launch-ram-mb" id="lv-ram-mb">${esc(suggested)} MB</span>
          <span class="sync-pill ${tierTone}" id="lv-ram-tier">${esc(tierText)}</span>
        </div>
        <div class="launch-auto-gauge" aria-hidden="true"><i style="width:${pct}%"></i></div>
        <div class="launch-ram-ticks"><span>1 GB</span><span>4 GB</span><span>8 GB</span><span>12 GB</span><span>16 GB+</span></div>
        <div class="launch-auto-foot">
          <div class="launch-reason-chips">${chips || `<span class="launch-chip-mini">已按 ${esc(recommendation.mod_count ?? 0)} 个 Mod 动态分配</span>`}</div>
          <button type="button" class="small ghost" data-memory-adopt>切到手动滑条</button>
        </div>`;
    }
    const mb = Number(data.memory_mb || suggested);
    const [tierText, tierTone] = memoryTier(mb);
    return `<div class="launch-ram-display">
        <strong id="lv-ram-gb">${esc(formatGb(mb))}</strong>
        <span class="launch-ram-mb" id="lv-ram-mb">${esc(mb)} MB</span>
        <span class="sync-pill ${tierTone}" id="lv-ram-tier">${esc(tierText)}</span>
      </div>
      <div class="launch-memory">
        <input id="lv-memory-range" class="mc-slider" type="range" min="${min}" max="${max}" step="256" value="${esc(mb)}" aria-label="内存大小">
        <div class="launch-num-wrap">
          <input id="lv-memory-number" type="number" min="${min}" max="${max}" step="256" value="${esc(mb)}" aria-label="内存 MB">
          <span class="launch-memory-unit">MB</span>
        </div>
      </div>
      <div class="launch-ram-ticks"><span>${Math.round(min / 1024)} GB</span><span>4 GB</span><span>8 GB</span><span>16 GB</span><span>${Math.round(max / 1024)} GB</span></div>
      <div class="launch-presets">${[2048, 4096, 6144, 8192]
        .map((value) => `<button type="button" data-memory-preset="${value}">${Math.round(value / 1024)}G · ${value}</button>`)
        .join("")}<button type="button" data-memory-adopt>推荐 ${esc(suggested)}</button></div>`;
  }

  function windowMarkup(data, limits) {
    const resPresets = [
      [1280, 720, "720P", "标清"],
      [1600, 900, "900P", "均衡"],
      [1920, 1080, "1080P", "高清"],
      [2560, 1440, "2K", "高分"],
    ];
    return `<div class="launch-tile-head">
        <div>
          <h3>🖥️ 画面与玩家档案</h3>
          <small class="launch-tile-sub">初始窗口比例 · 离线皮肤标识</small>
        </div>
        <span class="sync-pill" id="lv-screen-ratio">16:9 宽屏</span>
      </div>
      <div class="launch-display-stage">
        <div class="launch-screen-box" id="lv-screen-box" style="--aspect:${(Number(data.width || 1280) / Math.max(1, Number(data.height || 720))).toFixed(3)}">
          <span id="lv-screen-dim">${esc(data.width)} × ${esc(data.height)}</span>
          <small>F11 全屏</small>
        </div>
        <div class="launch-res-grid">${resPresets
          .map(
            ([w, h, tag, sub]) =>
              `<button type="button" class="${Number(data.width) === w && Number(data.height) === h ? "active" : ""}" data-size-preset="${w}x${h}"><b>${tag}</b><small>${w}×${h} · ${sub}</small></button>`,
          )
          .join("")}</div>
      </div>
      <div class="launch-row launch-compact-inputs">
        <div class="launch-field"><label for="lv-width">宽度 px</label><input id="lv-width" type="number" min="${limits.width_min || 640}" max="${limits.size_max || 7680}" step="1" value="${esc(data.width)}"></div>
        <div class="launch-field"><label for="lv-height">高度 px</label><input id="lv-height" type="number" min="${limits.height_min || 480}" max="${limits.size_max || 7680}" step="1" value="${esc(data.height)}"></div>
        <div class="launch-field launch-id-field">
          <label for="lv-username">游戏内 ID（仅本地离线）</label>
          <div class="launch-id-box"><img src="${esc(avatarUrl(userId))}" alt="" width="28" height="28"><input id="lv-username" maxlength="16" value="${esc(data.username)}" placeholder="玩家 ID"></div>
        </div>
      </div>`;
  }

  function javaMarkup(data, list) {
    const rows = list.length
      ? list
          .map((item) => {
            const active = item.path === data.java_path;
            const tone = item.major
              ? `<span class="ok">Java ${esc(item.major)}</span>`
              : `<span class="ok">未探测</span>`;
            return `<label class="launch-java-item ${active ? "active" : ""}">
              <input type="radio" name="lv-java" value="${esc(item.path)}" ${active ? "checked" : ""}>
              <span class="meta"><b>${esc(item.version || "未知版本")} · ${esc(item.vendor || "未知发行方")}</b><small>${esc(item.path)}</small><small>${esc(item.arch || "")} ${item.source === "mojang" ? "· Mojang 运行时" : ""}</small></span>
              ${tone}
            </label>`;
          })
          .join("")
      : `<div class="launch-java-empty">尚未探测到 Java，点击「扫描本机 Java」或手动指定路径。</div>`;
    return `<div class="launch-java">
        <div class="launch-tile-head">
          <div><h3>Java 运行环境</h3><small class="launch-tile-sub">推荐 Java 17 – 21 运行 Minecraft 1.20.1</small></div>
          <div class="launch-presets"><button type="button" class="small" id="lv-java-scan">扫描本机 Java</button><button type="button" class="small ghost" id="lv-java-manual">手动路径</button></div>
        </div>
        <div class="launch-java-list" id="lv-java-list">${rows}</div>
      </div>`;
  }

  /// Mirror of the backend parser: whitespace separates tokens, quotes group.
  function splitJvmText(text) {
    const raw = String(text || "").trim();
    if (!raw) return [];
    const tokens = [];
    let buffer = "";
    let quote = null;
    for (const char of raw) {
      if (quote) {
        if (char === quote) quote = null;
        else buffer += char;
      } else if (char === "'" || char === '"') {
        quote = char;
      } else if (/\s/.test(char)) {
        if (buffer) {
          tokens.push(buffer);
          buffer = "";
        }
      } else {
        buffer += char;
      }
    }
    if (quote) throw new Error("引号未闭合");
    if (buffer) tokens.push(buffer);
    return tokens;
  }

  function joinJvmTokens(tokens) {
    return tokens
      .map((token) => (/\s/.test(token) ? `"${token}"` : token))
      .join(" ");
  }

  function draftJvmTokens() {
    try {
      return splitJvmText(draft?.jvm_args || "");
    } catch {
      return [];
    }
  }

  /// Reject the same options the server rejects, so the GUI explains itself.
  function jvmProblem(token) {
    if (!token.startsWith("-"))
      return `「${token}」不是以 - 开头的 JVM 选项`;
    if (/^-(Xms|Xmx|Xmn)/.test(token) || /^-XX:(Initial|Max|Min)HeapSize/.test(token))
      return "堆内存请用上方「内存分配」设置，自定义参数不能包含 -Xms / -Xmx / -Xmn";
    if (/^(-cp|-classpath|--class-path|-jar|-p|--module-path|-m|--module)/.test(token))
      return `启动器保留的 ${token.split("=", 1)[0]} 选项不能自定义`;
    if (token.includes('"') || token.includes("'"))
      return "参数值里不能包含引号";
    return "";
  }

  function setJvmError(message) {
    const node = root.querySelector("#lv-jvm-error");
    if (!node) return;
    node.textContent = message || "";
    node.hidden = !message;
  }

  function addJvmArgs(text) {
    try {
      const incoming = splitJvmText(text);
      if (!incoming.length) return false;
      const tokens = draftJvmTokens();
      for (const token of incoming) {
        const problem = jvmProblem(token);
        if (problem) throw new Error(problem);
        if (!tokens.includes(token)) tokens.push(token);
      }
      draft.jvm_args = joinJvmTokens(tokens);
      setJvmError("");
      paintJvmChips();
      return true;
    } catch (error) {
      setJvmError(error.message);
      return false;
    }
  }

  /// Paint the chip list in place so typing in the add box keeps its focus.
  function paintJvmChips() {
    const box = root.querySelector("#lv-jvm-chips");
    if (!box) return;
    const tokens = draftJvmTokens();
    if (!tokens.length) {
      box.innerHTML = `<span class="launch-jvm-empty">还没有自定义参数</span>`;
      return;
    }
    box.innerHTML = tokens
      .map(
        (token, index) =>
          `<span class="launch-jvm-chip"><code>${esc(token)}</code><button type="button" data-jvm-remove="${index}" aria-label="移除 ${esc(token)}">×</button></span>`,
      )
      .join("");
    box.querySelectorAll("[data-jvm-remove]").forEach((button) => {
      button.onclick = () => {
        const list = draftJvmTokens();
        list.splice(Number(button.dataset.jvmRemove), 1);
        draft.jvm_args = joinJvmTokens(list);
        setJvmError("");
        paintJvmChips();
      };
    });
  }

  function jvmMarkup() {
    return `<div class="launch-jvm">
      <div class="launch-tile-head">
        <div><h3>自定义 JVM 参数</h3><small class="launch-tile-sub">内存（-Xms/-Xmx）由上方滑条统一托管</small></div>
      </div>
      <div class="launch-jvm-chips" id="lv-jvm-chips" aria-live="polite"></div>
      <div class="launch-jvm-add">
        <input id="lv-jvm-input" maxlength="500" spellcheck="false" placeholder="-XX:+UseG1GC 或 -Dfoo=bar，回车添加">
        <button type="button" class="small" id="lv-jvm-add">添加</button>
      </div>
      <p class="launch-jvm-error" id="lv-jvm-error" hidden></p>
    </div>`;
  }

  function paintStatus() {
    const host = root.querySelector("#lv-status");
    if (!host) return;
    // Build the skeleton once, then only patch text nodes.
    if (!host.dataset.built) {
      host.innerHTML = `<div class="launch-tile-head">
          <div><h3>📡 运行遥测</h3><small class="launch-tile-sub">本地进程与实时日志</small></div>
          <div class="launch-actions">
            <button type="button" class="small ghost" id="lv-log-toggle"></button>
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
        <div class="kv launch-sv-args-line" id="lv-sv-args-row" hidden><span>本次启动</span><b id="lv-sv-args"></b></div>
        <div class="launch-log" id="lv-log-wrap" hidden><pre id="lv-log-text"></pre></div>`;
      host.dataset.built = "1";
      logOffset = -1;
      logLines = 0;
      host.querySelector("#lv-refresh").onclick = () => refreshStatus();
      host.querySelector("#lv-log-toggle").onclick = () => toggleLog();
      host.querySelector("#lv-export").onclick = () => exportLog();
    }
    const game = status?.game;
    const running = Boolean(status?.running);
    const st = status?.state || state();
    root.querySelector("#lv-beacon-stage")?._setLauncherState?.(
      running ? "running" : st.state === "ready" ? "ready" : "not_installed",
    );
    setText(host, "#lv-sv-version", `${st.minecraft} / ${st.loader} ${st.loader_version}`);
    setText(host, "#lv-sv-state", st.detail || "");
    setText(host, "#lv-sv-java", settings().java_path || "未选择");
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
    const argsRow = host.querySelector("#lv-sv-args-row");
    if (argsRow) {
      argsRow.hidden = !game;
      if (game)
        setText(
          host,
          "#lv-sv-args",
          `${game.settings?.memory_mb} MB · ${game.settings?.width}×${game.settings?.height}` +
            (game.settings?.jvm_args?.length
              ? ` · 自定义 JVM ${game.settings.jvm_args.length} 项`
              : ""),
        );
    }
    const logButton = host.querySelector("#lv-log-toggle");
    if (logButton) {
      const label = showLog ? "隐藏日志" : "查看日志";
      if (logButton.textContent !== label) logButton.textContent = label;
      logButton.className = "small" + (showLog ? "" : " ghost");
    }
    const wrap = host.querySelector("#lv-log-wrap");
    if (wrap) wrap.hidden = !showLog;
    const failButton = root.querySelector("#lv-ai-failure");
    if (failButton) failButton.hidden = !status?.failure?.path;
    syncToggle();
    if (showLog) paintLog();
  }

  // ---- AI diagnosis section ----------------------------------------------

  /// Default folder shown in the native open dialog: the launcher logs dir.
  function defaultLogFolder() {
    const dir = state().minecraft_dir || "";
    return dir ? dir.replace(/[\\/]+$/, "") + "\\logs" : "启动日志目录";
  }

  function bindAi() {
    const card = root.querySelector("#lv-ai-card");
    if (!card) return;
    root.querySelector("#lv-ai-hint").textContent = "默认位置：" + defaultLogFolder();
    root.querySelector("#lv-ai-pick").onclick = () => pickAnalysisLog();
    root.querySelector("#lv-ai-failure").onclick = () => {
      const failure = status?.failure;
      if (failure?.path) analyzeSource({ path: failure.path, label: "上次失败日志" });
    };
    root.querySelector("#lv-ai-file").onchange = (event) => {
      const file = event.target.files?.[0];
      if (file) analyzeSource({ file });
    };
  }

  /// Prefer the server-side native dialog (opens at the default folder).  On
  /// platforms without it, fall back to the browser file picker.
  async function pickAnalysisLog() {
    const button = root.querySelector("#lv-ai-pick");
    if (!button || aiBusy) return;
    button.disabled = true;
    const original = button.textContent;
    button.textContent = "等待选择…";
    try {
      const picked = await api("/launch/logs/pick", { method: "POST" });
      if (picked.cancelled) return;
      await analyzeSource({ path: picked.path, label: picked.name });
    } catch (error) {
      if (/仅支持 Windows|未找到 PowerShell|无法打开文件选择器|不支持/.test(error.message)) {
        const input = root.querySelector("#lv-ai-file");
        input.value = "";
        input.click();
      } else {
        toast(error.message);
      }
    } finally {
      if (button.isConnected) {
        button.disabled = aiBusy;
        button.textContent = original;
      }
    }
  }

  /// Stream one diagnosis into the AI section's own console.
  async function analyzeSource(source) {
    const button = root.querySelector("#lv-ai-pick");
    const wrapEl = root.querySelector("#lv-ai-wrap");
    const pre = root.querySelector("#lv-ai-text");
    if (!pre || aiBusy) return;
    aiBusy = true;
    wrapEl.hidden = false;
    pre.textContent = "";
    if (button) {
      button.disabled = true;
      button.textContent = "分析中…";
    }
    append(`即将分析：${source.label || source.path || source.file?.name || "日志"}\n`);
    let finished = false;
    try {
      const body = new FormData();
      if (source.file) body.append("file", source.file, source.file.name);
      else body.append("path", source.path);
      body.append("use_latest", "false");
      body.append("followup", "true");
      const response = await fetch("/api/launch/logs/analyze", {
        method: "POST",
        body,
        credentials: "same-origin",
      });
      if (!response.ok) {
        let detail = "分析失败";
        try {
          const problem = await response.json();
          if (typeof problem.detail === "string") detail = problem.detail;
        } catch {
          /* keep the generic message */
        }
        throw new Error(detail);
      }
      if (!response.body) throw new Error("浏览器不支持流式响应");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";
        for (const frame of frames) {
          if (consumeFrame(frame) === "done") finished = true;
        }
      }
      if (buffer.trim()) consumeFrame(buffer);
    } catch (error) {
      append(`\n[错误] ${error.message}\n`);
    } finally {
      aiBusy = false;
      if (!root.isConnected) return;
      const pick = root.querySelector("#lv-ai-pick");
      if (pick) {
        pick.disabled = false;
        pick.textContent = "选择日志并分析";
      }
      if (!finished) append("\n（分析中断）\n");
      pre.scrollTop = pre.scrollHeight;
    }
  }

  function append(text) {
    const pre = root.querySelector("#lv-ai-text");
    if (!pre) return;
    pre.append(document.createTextNode(text));
    pre.scrollTop = pre.scrollHeight;
  }

  // ---- log export ---------------------------------------------------------

  async function exportLog() {
    const button = root.querySelector("#lv-export");
    if (!button) return;
    button.disabled = true;
    const original = button.textContent;
    button.textContent = "等待选择…";
    try {
      const result = await api("/launch/logs/export", { method: "POST" });
      if (result.cancelled) return;
      toast(`日志已导出到 ${result.path}`);
    } catch (error) {
      if (/仅支持 Windows|未找到 PowerShell|无法打开文件选择器|不支持/.test(error.message)) {
        window.location.href = "/api/launch/logs/download";
      } else {
        toast(error.message);
      }
    } finally {
      if (button.isConnected) {
        button.disabled = false;
        button.textContent = original;
      }
    }
  }

  /// Parse one SSE frame and render it.  Returns "done" when the server ends.
  function consumeFrame(frame) {
    let event = "message";
    const dataLines = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return "";
    let payload;
    try {
      payload = JSON.parse(dataLines.join("\n"));
    } catch {
      return "";
    }
    if (event === "start") {
      append(
        `\n── AI 日志解析 ──\n` +
          `文件    ${payload.file}\n` +
          `大小    ${Number(payload.bytes).toLocaleString()} 字节 · ${payload.lines} 行\n` +
          `模式    ${payload.mode}${payload.model ? " · " + payload.model : ""}\n` +
          (payload.offline_mode ? "离线    是（认证失败属正常现象）\n" : "") +
          "\n",
      );
    } else if (event === "stage") {
      append(`· ${payload.text}\n`);
    } else if (event === "error") {
      append(`\n[错误] ${payload.message}\n`);
    } else if (event === "result") {
      append(renderResult(payload));
    } else if (event === "done") {
      append(payload.ok ? "\n── 分析完成 ──\n" : "\n── 分析失败 ──\n");
      return "done";
    }
    return "";
  }

  function renderResult(result) {
    const lines = [];
    const severity = String(result.severity || "unknown").toUpperCase();
    lines.push(`结论    ${severity}${result.partial ? "（仅第一轮）" : ""}`);
    if (result.model) lines.push(`模型    ${result.model}`);
    lines.push("");
    lines.push(wrap(result.summary || "（无摘要）"));
    if (result.causes?.length) {
      lines.push("");
      lines.push("原因：");
      result.causes.forEach((cause, index) => {
        lines.push(`${index + 1}. ${cause.symptom || "未命名"}`);
        if (cause.cause) lines.push(`   说明：${cause.cause}`);
        if (cause.evidence) lines.push(`   证据：${cause.evidence}`);
      });
    }
    if (result.next_steps?.length) {
      lines.push("");
      lines.push("建议：");
      for (const step of result.next_steps) lines.push(`  · ${step}`);
    }
    if (result.benign_filtered) {
      lines.push("");
      lines.push(`（已忽略 ${result.benign_filtered} 条离线模式的正常提示）`);
    }
    return lines.join("\n") + "\n";
  }

  /// Keep long model prose readable inside the <pre>.
  function wrap(text, width = 72) {
    const output = [];
    for (const paragraph of String(text).split("\n")) {
      let line = "";
      for (const char of paragraph) {
        line += char;
        if (line.length >= width) {
          output.push(line);
          line = "";
        }
      }
      output.push(line);
    }
    return output.join("\n");
  }

  function setText(host, selector, value) {
    const node = host.querySelector(selector);
    if (node && node.textContent !== String(value)) node.textContent = String(value);
  }

  function toggleLog() {
    showLog = !showLog;
    if (!showLog) logOffset = -1;
    paintStatus();
    if (showLog) paintLog();
  }

  /// The dock button doubles as start and stop, so it always reflects the
  /// process state: running → 危险色「停止游戏」, otherwise 主色「启动游戏」.
  function syncToggle() {
    const button = root.querySelector("#lv-toggle");
    const note = root.querySelector("#lv-dock-note");
    if (!button) return;
    const running = Boolean(status?.running);
    const game = status?.game;
    if (running) {
      button.textContent = "停止游戏";
      button.className = "danger";
      button.disabled = false;
      if (note)
        note.textContent = `PID ${game.pid} · ${game.settings?.memory_mb ?? ""} MB · ${game.settings?.width ?? ""}×${game.settings?.height ?? ""}`;
      return;
    }
    button.textContent = "启动游戏";
    button.className = "";
    button.disabled = !state().launchable;
    if (note)
      note.textContent = state().launchable
        ? "启动前会自动保存当前配置"
        : state().detail || "游戏本体未就绪";
  }

  /// Append only what is new. A full re-read of the tail every poll made the
  /// panel flash, so the server hands back a byte offset we feed forward.
  async function paintLog() {
    const pre = root.querySelector("#lv-log-text");
    if (!pre || logBusy) return;
    logBusy = true;
    try {
      const query = logOffset < 0 ? "?lines=160" : `?offset=${logOffset}`;
      const data = await api("/launch/logs" + query);
      logOffset = Number(data.offset ?? 0);
      if (data.reset) {
        pre.textContent = data.text || "（还没有日志）";
        logLines = pre.textContent.split("\n").length;
        pre.scrollTop = pre.scrollHeight;
        return;
      }
      if (!data.text) return;
      const nearBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
      pre.append(document.createTextNode(data.text));
      logLines += data.text.split("\n").length - 1;
      if (logLines > LOG_LINE_CAP) {
        // Drop the oldest half so a long session cannot grow forever.
        const kept = pre.textContent.split("\n").slice(-Math.floor(LOG_LINE_CAP / 2));
        pre.textContent = kept.join("\n") + "\n";
        logLines = kept.length;
      }
      if (nearBottom) pre.scrollTop = pre.scrollHeight;
    } catch (error) {
      const target = root.querySelector("#lv-log-text");
      if (target && !target.textContent) target.textContent = error.message;
    } finally {
      logBusy = false;
    }
  }

  // ---- bind --------------------------------------------------------------

  function syncMemoryBody() {
    const host = root.querySelector("#lv-memory-body");
    if (!host) return;
    const data = settings();
    host.innerHTML = memoryBodyMarkup(data, boot.recommendation || {}, boot.limits || {});
    bindMemory();
    bindRangeSliders(host);
  }

  function bindMemory() {
    const memoryBody = root.querySelector("#lv-memory-body");
    if (!memoryBody) return;
    memoryBody.querySelectorAll("[data-memory-adopt]").forEach((button) => {
      button.onclick = () => {
        draft.memory_mode = "manual";
        draft.memory_mb = boot.recommendation?.suggested_mb || 4096;
        paint();
      };
    });
    memoryBody.querySelectorAll("[data-memory-preset]").forEach((button) => {
      button.onclick = () => {
        draft.memory_mb = Number(button.dataset.memoryPreset);
        syncMemoryInputs();
      };
    });
    const range = memoryBody.querySelector("#lv-memory-range");
    const number = memoryBody.querySelector("#lv-memory-number");
    const sync = (value) => {
      const clamped = Math.min(
        boot.limits.memory_max,
        Math.max(boot.limits.memory_min, Number(value) || boot.limits.memory_min),
      );
      draft.memory_mb = clamped;
      syncMemoryInputs();
    };
    if (range) range.oninput = (event) => sync(event.target.value);
    if (number) number.oninput = (event) => sync(event.target.value);
  }

  function syncMemoryInputs() {
    const range = root.querySelector("#lv-memory-range");
    const number = root.querySelector("#lv-memory-number");
    const gbEl = root.querySelector("#lv-ram-gb");
    const mbEl = root.querySelector("#lv-ram-mb");
    const tierEl = root.querySelector("#lv-ram-tier");
    if (range) {
      range.value = draft.memory_mb;
      bindRangeSliders(range.parentElement || root);
    }
    if (number) number.value = draft.memory_mb;
    if (gbEl) gbEl.textContent = formatGb(draft.memory_mb);
    if (mbEl) mbEl.textContent = `${draft.memory_mb} MB`;
    if (tierEl) {
      const [label, tone] = memoryTier(draft.memory_mb);
      tierEl.textContent = label;
      tierEl.className = `sync-pill ${tone}`;
    }
    root.querySelectorAll("[data-memory-preset]").forEach((button) => {
      button.classList.toggle("active", Number(button.dataset.memoryPreset) === draft.memory_mb);
    });
  }

  function bind() {
    root.querySelectorAll("[data-adv-tab]").forEach((button) => {
      button.onclick = () => switchAdvTab(button.dataset.advTab);
    });
    root.querySelectorAll("[data-memory-mode]").forEach((button) => {
      button.onclick = () => {
        if (draft.memory_mode === button.dataset.memoryMode) return;
        draft.memory_mode = button.dataset.memoryMode;
        if (draft.memory_mode === "manual")
          draft.memory_mb = boot.recommendation?.suggested_mb || draft.memory_mb;
        root.querySelectorAll("[data-memory-mode]").forEach((item) =>
          item.classList.toggle("active", item.dataset.memoryMode === draft.memory_mode),
        );
        syncMemoryBody();
      };
    });
    syncMemoryBody();

    root.querySelectorAll("[data-size-preset]").forEach((button) => {
      button.onclick = () => {
        const [w, h] = button.dataset.sizePreset.split("x").map(Number);
        draft.width = w;
        draft.height = h;
        const width = root.querySelector("#lv-width");
        const height = root.querySelector("#lv-height");
        if (width) width.value = w;
        if (height) height.value = h;
        syncScreenPreview();
      };
    });
    const width = root.querySelector("#lv-width");
    const height = root.querySelector("#lv-height");
    const username = root.querySelector("#lv-username");
    if (width)
      width.oninput = () => {
        draft.width = Number(width.value) || draft.width;
        syncScreenPreview();
      };
    if (height)
      height.oninput = () => {
        draft.height = Number(height.value) || draft.height;
        syncScreenPreview();
      };
    syncScreenPreview();
    if (username) username.oninput = () => (draft.username = username.value);

    const jvmInput = root.querySelector("#lv-jvm-input");
    const jvmAdd = root.querySelector("#lv-jvm-add");
    const addJvmFromInput = () => {
      if (!jvmInput) return;
      if (addJvmArgs(jvmInput.value)) {
        jvmInput.value = "";
        jvmInput.focus();
      }
    };
    if (jvmAdd) jvmAdd.onclick = addJvmFromInput;
    if (jvmInput)
      jvmInput.onkeydown = (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          addJvmFromInput();
        }
      };
    paintJvmChips();

    root.querySelectorAll('input[name="lv-java"]').forEach((input) => {
      input.onchange = () => {
        draft.java_path = input.value;
        root.querySelectorAll(".launch-java-item").forEach((item) =>
          item.classList.toggle(
            "active",
            item.querySelector("input")?.value === draft.java_path,
          ),
        );
      };
    });

    const scan = root.querySelector("#lv-java-scan");
    if (scan)
      scan.onclick = async () => {
        scan.disabled = true;
        scan.textContent = "扫描中…";
        try {
          const data = await api("/launch/java/scan", { method: "POST", body: { store: true } });
          boot.java = data.items;
          if (!draft.java_path) draft.java_path = preferJava(data.items);
          toast(`找到 ${data.found.length} 个 Java`);
          paint();
        } catch (error) {
          toast(error.message);
          scan.disabled = false;
          scan.textContent = "扫描本机 Java";
        }
      };

    const manual = root.querySelector("#lv-java-manual");
    if (manual)
      manual.onclick = () => {
        const value = window.prompt("Java 可执行文件完整路径（例如 C:\\Program Files\\Java\\jdk-21\\bin\\java.exe）", draft.java_path || "");
        if (!value) return;
        draft.java_path = value.trim();
        if (!boot.java.some((item) => item.path === draft.java_path))
          boot.java = [
            { path: draft.java_path, version: "手动指定", vendor: "", arch: "", major: 0, source: "manual" },
            ...boot.java,
          ];
        paint();
      };

    const save = root.querySelector("#lv-save");
    if (save)
      save.onclick = async () => {
        save.disabled = true;
        try {
          await persist();
          toast("启动配置已保存");
        } catch (error) {
          toast(error.message);
        } finally {
          save.disabled = false;
        }
      };

    // One dock button drives both start and stop; the label decides the action.
    const toggle = root.querySelector("#lv-toggle");
    if (toggle)
      toggle.onclick = async () => {
        const stopping = Boolean(status?.running);
        toggle.disabled = true;
        toggle.textContent = stopping ? "正在停止…" : "正在启动…";
        try {
          if (stopping) {
            const result = await api("/launch/stop", { method: "POST" });
            toast(result.ok ? "游戏已停止" : result.reason);
          } else {
            await persist();
            const result = await api("/launch/start", {
              method: "POST",
              body: {
                memory_mb: draft.memory_mode === "manual" ? draft.memory_mb : 0,
                width: draft.width,
                height: draft.height,
                java_path: draft.java_path,
                username: draft.username,
              },
            });
            toast(`已启动，PID ${result.game.pid}`);
            showLog = true;
          }
        } catch (error) {
          toast(error.message);
        }
        await refreshStatus();
        syncToggle();
      };
  }

  async function persist() {
    const body = {
      memory_mode: draft.memory_mode,
      memory_mb: draft.memory_mb,
      width: draft.width,
      height: draft.height,
      jvm_args: draft.jvm_args,
      java_path: draft.java_path,
      username: draft.username,
    };
    const data = await api("/launch/settings", { method: "PUT", body });
    boot.settings = data.settings;
    draft = { ...data.settings };
    return body;
  }

  await load();
  // Stop all pollers when the user leaves the page.
  const stop = () => {
    clearTimeout(timer);
    clearTimeout(installTimer);
    clearTimeout(modSyncTimer);
  };
  window.addEventListener("hashchange", stop, { once: true });
}
