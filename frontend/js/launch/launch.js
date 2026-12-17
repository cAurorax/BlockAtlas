import {createDiagnostics} from './launch-diagnostics.js';
import {downloadActive, installMarkup, modSyncMarkup, renderInstall, renderStatus, setText} from './launch-panels.js';
import {paintSync} from '../packs/directory-sync.js';
// 启动游戏：固定 Minecraft 1.20.1 / Fabric 0.19.4，只暴露启动期可调项
// （内存、窗口大小、窗口标题、Java），设置按用户存库，启动后轮询进程状态。
import {item as sprite} from '../shared/items.js';
import { mountVoxelDiorama, bindRangeSliders } from "../shared/voxel-3d.js";
import {esc, formatGb, memoryTier, memoryMarkup, memoryBodyMarkup, windowMarkup, javaRows, javaMarkup} from "./launch-fields.js";
import {splitJvmText, mergeAssistantJvm, joinJvmTokens, jvmProblem} from "./launch-jvm.js";
export {isAssistantJvmArg} from "./launch-jvm.js";

// A fast round trip through the hotbar may remount this view before the
// last write finishes. Wait for the write before reading this tab's settings.
let writingSettings = Promise.resolve();

export async function applyAssistantJvm(api, tokens) {
  // Let an open launcher merge with its live, potentially unsaved draft.
  const page = document.querySelector("#content");
  if (page?.applyAssistantJvm) return page.applyAssistantJvm(tokens);
  const request = writingSettings.then(async () => {
    const {settings} = await api("/launch/settings");
    const {args, count} = mergeAssistantJvm(settings.jvm_args, tokens);
    if (count) await api("/launch/settings", {method:"PUT", body:{...settings, jvm_args:args}});
    return count;
  });
  writingSettings = request.catch(() => {});
  return request;
}

export async function launchView({ api, toast, userId = 0 }) {
  const root = document.querySelector("#content");
  if (!root) return;

  let boot = null; // /launch/settings payload
  let status = null; // /launch/status payload
  let draft = null; // unsaved form state
  let timer = null;
  let updatingInstall = false;
  let saveTimer = null;
  let saving = null;
  let activeAdvTab = "java";
  const diagnostics = createDiagnostics({api, toast, chooseNative});
  let statusRequest = 0;
  let pickerRequest = null;

  // ---- helpers -----------------------------------------------------------

  const state = () => boot?.state || {};
  const settings = () => draft || boot?.settings || {};
  const isInstalled = () => Boolean(state().launchable);
  const activeDownload = () => downloadActive(status?.install);
  function requireGame() {
    if (isInstalled()) return true;
    toast("请先安装游戏本体");
    return false;
  }

  async function load() {
    await writingSettings;
    if (!root.isConnected) return;
    const [data, snapshot] = await Promise.all([api("/launch/settings"), api("/launch/status")]);
    if (!root.isConnected) return;
    boot = data;
    status = snapshot;
    boot.state = snapshot.state;
    draft = { ...data.settings };
    if (!draft.java_path) draft.java_path = preferJava(data.java);
    paint();
    if (isInstalled()) diagnostics.announceFailure(status?.failure);
    schedule();
    if (isInstalled()) updateContent(data);
  }

  async function updateContent(initial) {
    const folder = state().minecraft_dir;
    try {
      const [mods, shaders] = await Promise.all([
        initial ? {plan:initial.mod_sync} : api("/launch/mods/plan"),
        api("/launch/shaders/plan"),
      ]);
      if (!root.isConnected || !isInstalled() || folder !== state().minecraft_dir) return;
      if(mods.plan.error)toast(mods.plan.error);
      boot.mod_sync = mods.plan;
      boot.shader_sync = shaders.plan;
      paintModSync();
    } catch (error) {
      if (root.isConnected && isInstalled() && folder === state().minecraft_dir) toast(error.message);
    }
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
    if (!root.isConnected || updatingInstall) return;
    const request = ++statusRequest;
    let next;
    try {
      next = await api("/launch/status");
    } catch (error) {
      if (request === statusRequest && root.isConnected) schedule();
      return;
    }
    if (request !== statusRequest || !root.isConnected) return;
    applyStatus(next);
    if (isInstalled()) diagnostics.announceFailure(status?.failure);
    schedule();
  }

  function applyStatus(next) {
    const wasActive = activeDownload();
    const wasSyncing = status?.sync?.status==='running';
    const changed = state().minecraft_dir !== next.state.minecraft_dir || isInstalled() !== next.state.launchable;
    // Log cursors must not follow a switch of game directory.
    const source = (s) => s?.game?.log || s?.failure?.log || "";
    if (changed || source(next) !== source(status)) {
      diagnostics.close();
    }
    status = next;
    boot.state = next.state;
    if (changed) {
      boot.mod_sync = boot.shader_sync = {};
      paintModSync();
      if (isInstalled()) updateContent();
    }
    if(wasSyncing && status.sync?.status!=='running' && isInstalled() && !changed)updateContent();
    paintDirectoryProgress();
    if (wasActive && next.install?.status === "success") toast("游戏本体安装完成");
    paintInstall();
    paintStatus();
  }

  function schedule() {
    clearTimeout(timer);
    if (!root.isConnected || updatingInstall) return;
    // One snapshot owns both the game process and the installation, including
    // an installation started in another tab or paused before a reload.
    if (status?.sync?.status === "running") {
      timer = setTimeout(refreshStatus, 500);
    } else if (activeDownload() || state().state === "installing" || status?.running) {
      timer = setTimeout(refreshStatus, status.install?.status === "paused" ? 2500 : activeDownload() ? 850 : 2000);
    }
  }

  // ---- paint -------------------------------------------------------------

  function switchAdvTab(tab) {
    activeAdvTab = tab || "java";
    root.querySelectorAll("[data-adv-tab]").forEach((btn) => {
      const on = btn.dataset.advTab === activeAdvTab;
      btn.classList.toggle("active", on);
      btn.tabIndex=on?0:-1;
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
            <span id="lv-state-badge"></span>
            <div class="launch-pin">
              <span>MC ${esc(version.minecraft)}</span>
              <span>${esc((version.loader || "").toUpperCase())} ${esc(version.loader_version)}</span>
              <span>${esc(boot?.mods?.planning_count ?? 0)} MODS</span>
            </div>
          </div>
          <h1>${sprite("launch",32)}启动游戏</h1>
          <p class="launch-dock-note" id="lv-dock-note"></p>
          <div class="launch-hero-actions">
            <button type="button" id="lv-toggle">启动游戏</button>
            <label id="lv-chat-option" title="G 打开助手，H 截图提问。默认随问题附上血量、群系等游戏状态，可在助手中关闭。本次启动允许游戏读取会话并使用模型。只在信任整合包时开启。">
              <input type="checkbox" id="lv-game-chat">游戏内助手 <kbd>G</kbd>
            </label>
          </div>
          <div id="lv-install-slot">${installMarkup(state())}</div>
        </div>
        <div class="launch-beacon-stage" id="lv-beacon-stage" aria-label="3D 信标启动核心"></div>
      </section>

      <div class="launch-bento">
        <section class="launch-card launch-tile-ram">
          ${memoryMarkup(data, recommendation, limits)}
        </section>
        <section class="launch-card launch-tile-display">
          ${windowMarkup(data, limits, userId)}
        </section>
        <section class="launch-card launch-tile-mods">
          <div id="lv-mod-sync-slot">${modSyncMarkup(isInstalled() ? boot : null)}</div>
        </section>
        <aside class="launch-card launch-status launch-tile-status" id="lv-status"></aside>
      </div>

      <section class="launch-card launch-advanced">
        <div class="launch-adv-head">
          <div class="launch-adv-tabs" role="tablist" aria-label="高级运行设置">
            <button type="button" role="tab" data-adv-tab="java" aria-selected="true">${sprite("java")}Java 环境</button>
            <button type="button" role="tab" data-adv-tab="jvm" aria-selected="false">${sprite("settings")}JVM 参数</button>
          </div>
        </div>
        <div class="launch-adv-pane" data-adv-pane="java">
          ${javaMarkup(data, boot?.java || [])}
        </div>
        <div class="launch-adv-pane" data-adv-pane="jvm" hidden>
          ${jvmMarkup()}
        </div>
      </section>`;
    mountVoxelDiorama(root.querySelector("#lv-beacon-stage"), { preset: "launcher" });
    bindInstall();
    paintInstall();
    bindModSync();
    bind();
    switchAdvTab(activeAdvTab);
    paintStatus();
  }

  function paintInstall() {
    renderInstall(root, state(), status, updatingInstall);
  }

  function paintModSync() {
    const slot = root.querySelector("#lv-mod-sync-slot");
    if (!slot || !boot) return;
    const expanded = new Set(Array.from(slot.querySelectorAll("[data-installed][open]"), item => item.dataset.installed));
    slot.innerHTML = modSyncMarkup(isInstalled() ? boot : null);
    for (const item of slot.querySelectorAll("[data-installed]")) item.open = expanded.has(item.dataset.installed);
    bindModSync();
  }

  function bindModSync() {
    root.querySelectorAll('[data-open-folder]').forEach(button => {
      button.onclick = async () => {
        if (!requireGame()) return;
        button.disabled = true;
        try { await api('/launch/folders/' + button.dataset.openFolder, {method:'POST'}); }
        catch (error) { toast(error.message); }
        finally { button.disabled = false; }
      };
    });
    paintDirectoryProgress();
  }

  function paintDirectoryProgress(){
    const panel = root.querySelector('#lv-sync-progress');
    if(!panel)return;
    if(status?.sync?.status==='running'||(!panel.hidden&&status?.sync?.status!=='idle')){
      paintSync(panel,status.sync,esc);
    }else panel.hidden=true;
  }

  // Keep the picker cancellable even when a blocked shell extension stops
  // Windows from showing a dialog. Disconnecting the fetch closes its host.
  async function chooseNative(route, button) {
    if (pickerRequest) throw new Error("请先完成当前选择");
    const controller = pickerRequest = new AbortController();
    const {onclick, disabled, innerHTML} = button;
    button.disabled = false;
    button.textContent = "取消等待";
    button.onclick = () => controller.abort();
    try {
      return await api(route, {method:"POST", signal:controller.signal});
    } catch (error) {
      if (controller.signal.aborted) return {cancelled:true};
      throw error;
    } finally {
      pickerRequest = null;
      Object.assign(button, {onclick, disabled, innerHTML});
    }
  }

  function bindInstall() {
    const directory = root.querySelector("#lv-install-directory");
    const toggle = root.querySelector("[data-game-path]");
    const form = root.querySelector("#lv-directory");
    const apply = root.querySelector("#lv-apply-dir");
    const picker = root.querySelector("#lv-install-pick");
    const dirty = () => directory.value.trim() !== (state().install_dir || "");
    const submit = async (action) => {
      if (updatingInstall) return;
      const path = directory.value.trim();
      const move = action === "apply" || (action === "start" && dirty());
      if (move && !path) {
        directory.focus();
        toast("请输入完整路径或选择恢复默认");
        return;
      }
      const send = async (route, options = {method: "POST"}) => {
        const data = await api("/launch/install" + route, {...options, keepalive: true});
        const previous = route === "/directory" ? {running:false, game:null, failure:null} : status;
        if (root.isConnected) applyStatus({...previous, install: data.task, state: data.state});
        return data;
      };
      let retryStatus = false;
      updatingInstall = true;
      clearTimeout(timer);
      ++statusRequest; // an older progress snapshot cannot undo a pause
      paintInstall();
      syncToggle();
      try {
        if (move || action === "pick" || action === "default") {
          let selected = path;
          if (action === "pick") {
            const choice = await chooseNative("/launch/install/pick", picker);
            if (!root.isConnected || choice.cancelled) return;
            selected = choice.path;
          }
          const data = await send("/directory", {method:"PUT", body:{path: action === "default" ? "" : selected}});
          if (!root.isConnected) return;
          directory.value = data.state.install_dir;
          apply.hidden = true;
          if (action !== "start") return;
          if (data.state.launchable) {
            toast("已找到安装的游戏，可直接启动");
            return;
          }
        }
        await send(action === "start" ? "" : "/" + action);
      } catch (error) {
        if (root.isConnected) toast(error.message);
        retryStatus = true;
      } finally {
        updatingInstall = false;
        if (root.isConnected) {
          paintInstall();
          syncToggle();
          if (retryStatus) refreshStatus();
          else schedule();
        }
      }
    };
    toggle.onclick = () => {
      if (!requireGame()) return;
      toggle.setAttribute("aria-expanded", String(form.hidden));
      paintInstall();
    };
    directory.oninput = () => { apply.hidden = !dirty(); };
    form.onsubmit = (e) => { e.preventDefault(); if (dirty()) submit("apply"); };
    picker.onclick = () => submit("pick");
    root.querySelector("#lv-default-dir").onclick = () => submit("default");
    root.querySelector("#lv-install").onclick = () => submit("start");
    root.querySelector("#lv-reinstall").onclick = () => submit("start");
    for (const op of ["pause", "resume", "cancel"]) {
      root.querySelector("#lv-install-" + op).onclick = () => submit(op);
    }
  }

  function draftJvmTokens() {
    try {
      return splitJvmText(draft?.jvm_args || "");
    } catch {
      return [];
    }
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
      const args = joinJvmTokens(tokens);
      if (args.length > 2000) throw new Error("自定义 JVM 参数不能超过 2000 个字符");
      draft.jvm_args = args;
      saveSoon();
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
        saveSoon();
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

  function bindStatusActions(host) {
    host.querySelector("#lv-refresh").onclick = () => refreshStatus();
    host.querySelector("#lv-log-toggle").onclick = () => {
      if (requireGame()) diagnostics.open();
    };
    host.querySelector("#lv-export").onclick = event => {
      if (requireGame()) diagnostics.exportLog(event.currentTarget);
    };
  }

  function paintStatus() {
    renderStatus(root, status, status?.state || state(), settings().java_path || "未选择", bindStatusActions);
    syncToggle();
    diagnostics.refresh();
  }

  /// The dock button doubles as start and stop, so it always reflects the
  /// process state: running → 危险色「停止游戏」, otherwise 主色「启动游戏」.
  function syncToggle() {
    const button = root.querySelector("#lv-toggle");
    const note = root.querySelector("#lv-dock-note");
    if (!button) return;
    const running = Boolean(status?.running);
    const game = status?.game;
    button.hidden = !running && (!isInstalled() || activeDownload());
    const chatOption=root.querySelector("#lv-chat-option");
    if(chatOption)chatOption.hidden=running||button.hidden;
    if (running) {
      button.textContent = "停止游戏";
      button.className = "danger";
      button.disabled = false;
      if (note)
        note.textContent = `PID ${game.pid} · ${game.settings?.memory_mb ?? ""} MB · ${game.settings?.width ?? ""}×${game.settings?.height ?? ""}`+
          (game.settings?.game_chat?" · G 打开助手 · H 截图提问":"");
      return;
    }
    button.textContent = "启动游戏";
    button.className = "";
    button.disabled = !isInstalled() || updatingInstall || activeDownload() || status?.sync?.status === "running";
    if (note) note.textContent = "";
  }

  // ---- bind --------------------------------------------------------------

  function syncMemoryBody() {
    const host = root.querySelector("#lv-memory-body");
    if (!host) return;
    const data = settings();
    root.querySelectorAll("[data-memory-mode]").forEach((item) =>
      item.classList.toggle("active", item.dataset.memoryMode === data.memory_mode),
    );
    host.innerHTML = memoryBodyMarkup(data, boot.recommendation || {}, boot.limits || {});
    bindMemory();
    bindRangeSliders(host);
  }

  function bindMemory() {
    const memoryBody = root.querySelector("#lv-memory-body");
    if (!memoryBody) return;
    memoryBody.querySelectorAll("[data-memory-adopt]").forEach((button) => {
      button.onclick = () => {
        const wasManual = draft.memory_mode === "manual";
        draft.memory_mode = "manual";
        draft.memory_mb = boot.recommendation?.suggested_mb || 4096;
        if (wasManual) syncMemoryInputs();
        else syncMemoryBody();
        saveSoon();
      };
    });
    memoryBody.querySelectorAll("[data-memory-preset]").forEach((button) => {
      button.onclick = () => {
        draft.memory_mb = Number(button.dataset.memoryPreset);
        syncMemoryInputs();
        saveSoon();
      };
    });
    const range = memoryBody.querySelector("#lv-memory-range");
    const number = memoryBody.querySelector("#lv-memory-number");
    const sync = (event) => {
      // Intermediate digits (e.g. the "4" of 4096) must stay editable.
      const field = event.target;
      if (field.validity.valid) {
        draft.memory_mb = field.valueAsNumber;
        syncMemoryInputs();
      }
      saveSoon();
    };
    if (range) range.oninput = sync;
    if (number) number.oninput = sync;
  }

  function syncMemoryInputs() {
    const range = root.querySelector("#lv-memory-range");
    const number = root.querySelector("#lv-memory-number");
    const gbEl = root.querySelector("#lv-ram-gb");
    const mbEl = root.querySelector("#lv-ram-mb");
    const tierEl = root.querySelector("#lv-ram-tier");
    if (range) {
      range.value = draft.memory_mb;
      range.setAttribute("aria-valuetext",draft.memory_mb+" MB");
      const fill=100*(draft.memory_mb-Number(range.min))/Math.max(1,Number(range.max)-Number(range.min));
      range.previousElementSibling.style.setProperty("--charge",Math.min(100,Math.max(0,fill))+"%");
      bindRangeSliders(range.parentElement || root);
    }
    if (number && number.valueAsNumber !== draft.memory_mb) number.value = draft.memory_mb;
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
      button.onkeydown=e=>{
        const tabs=[...root.querySelectorAll('[data-adv-tab]')];
        const offset=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0;
        if(!offset)return;
        e.preventDefault();
        const next=tabs[(tabs.indexOf(button)+offset+tabs.length)%tabs.length];
        switchAdvTab(next.dataset.advTab);
        next.focus();
      };
    });
    root.querySelectorAll("[data-memory-mode]").forEach((button) => {
      button.onclick = () => {
        if (draft.memory_mode === button.dataset.memoryMode) return;
        draft.memory_mode = button.dataset.memoryMode;
        if (draft.memory_mode === "manual")
          draft.memory_mb = boot.recommendation?.suggested_mb || draft.memory_mb;
        syncMemoryBody();
        saveSoon();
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
        saveSoon();
      };
    });
    const width = root.querySelector("#lv-width");
    const height = root.querySelector("#lv-height");
    const username = root.querySelector("#lv-username");
    for (const field of [width, height]) {
      field.oninput = () => {
        if (field.validity.valid) {
          draft[field === width ? "width" : "height"] = field.valueAsNumber;
          syncScreenPreview();
        }
        saveSoon();
      };
    }
    syncScreenPreview();
    username.oninput = () => {
      draft.username = username.value;
      saveSoon();
    };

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

    const javaList = root.querySelector("#lv-java-list");
    const syncJava = () => {
      javaList.innerHTML = javaRows(draft, boot.java);
      setText(root, "#lv-sv-java", draft.java_path || "未选择");
    };
    javaList.onchange = ({target}) => {
      if (!target.matches('input[name="lv-java"]')) return;
      draft.java_path = target.value;
      saveSoon();
      javaList.querySelectorAll(".launch-java-item").forEach(item =>
        item.classList.toggle("active", item.contains(target)),
      );
      setText(root, "#lv-sv-java", draft.java_path);
    };

    const scan = root.querySelector("#lv-java-scan");
    if (scan)
      scan.onclick = async () => {
        scan.disabled = true;
        scan.textContent = "扫描中…";
        try {
          const data = await api("/launch/java/scan", { method: "POST", body: { store: true } });
          if (!scan.isConnected) return;
          const selected = boot.java.find(item => item.path === draft.java_path && item.source === "manual");
          boot.java = selected && !data.items.some(item => item.path === selected.path)
            ? [selected, ...data.items] : data.items;
          if (!draft.java_path) {
            draft.java_path = preferJava(data.items);
            saveSoon();
          }
          toast(`找到 ${data.found.length} 个 Java`);
          syncJava();
        } catch (error) {
          toast(error.message);
        } finally {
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
        saveSoon();
        if (!boot.java.some((item) => item.path === draft.java_path))
          boot.java = [
            { path: draft.java_path, version: "手动指定", vendor: "", arch: "", major: 0, source: "manual" },
            ...boot.java,
          ];
        syncJava();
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
            if (!requireGame()) return;
            const option = root.querySelector("#lv-game-chat");
            const gameChat = option.checked;
            const current = await persist(true);
            if (!root.isConnected) return;
            const result = await api("/launch/start", {
              method: "POST",
              body: {
                game_chat: gameChat,
                memory_mb: current.memory_mode === "manual" ? current.memory_mb : 0,
                width: current.width,
                height: current.height,
                java_path: current.java_path,
                username: current.username,
              },
            });
            option.checked = false;
            toast(gameChat?"已启动，进入世界后按 G 打开工坊助手，按 H 截图提问":`已启动，PID ${result.game.pid}`);
          }
        } catch (error) {
          toast(error.message);
        }
        await refreshStatus();
        syncToggle();
      };
  }

  function validationError(focus) {
    let first = "";
    for (const [id, label] of [["lv-memory-number", "内存 MB"], ["lv-width", "窗口宽度"], ["lv-height", "窗口高度"], ["lv-username", "游戏内 ID"]]) {
      const field = root.querySelector("#" + id);
      if (!field) continue;
      const hintId = id + "-error";
      const hint = root.querySelector("#" + hintId);
      if (field.validity.valid) {
        field.removeAttribute("aria-invalid");
        field.removeAttribute("aria-describedby");
        hint?.remove();
        continue;
      }
      const message = id === "lv-username"
        ? "游戏内 ID 需为 1–16 位字母、数字或下划线"
        : `${label}需为 ${field.min}–${field.max} 之间的整数`;
      if (!hint) {
        field.setAttribute("aria-invalid", "true");
        field.setAttribute("aria-describedby", hintId);
        const warning = document.createElement("small");
        warning.className = "launch-warning";
        warning.id = hintId;
        warning.textContent = message;
        if (id === "lv-memory-number") field.closest(".launch-memory").after(warning);
        else field.closest(".launch-field").append(warning);
      }
      if (!first && focus) field.focus();
      first ||= message;
    }
    return first;
  }

  function saveSoon() {
    clearTimeout(saveTimer);
    saveTimer = null;
    const issue = validationError(false);
    if (issue) return;
    saveTimer = setTimeout(flush, 400);
  }

  function flush() {
    if (saveTimer) persist().catch(error => {
      if (!root.isConnected) toast("启动配置未保存，" + error.message);
    });
  }

  async function persist(focus = false) {
    clearTimeout(saveTimer);
    saveTimer = null;
    const issue = validationError(focus);
    if (issue) throw new Error(issue);
    const body = { ...draft };
    const same = (a, b) => Object.keys(a).every(k => a[k] === b[k]);
    if (saving && same(body, saving.body)) return saving.request;
    if (!saving && same(body, boot.settings)) return body;
    // Serialize changes and only acknowledge the newest draft. In particular,
    // slow replies must never replace a partially typed screen size or ID.
    const request = writingSettings.then(async () => {
      const data = await api("/launch/settings", {method: "PUT", body, keepalive: true});
      boot.settings = data.settings;
      return data.settings;
    });
    saving = {body, request};
    writingSettings = request.catch(() => {});
    const current = () => saving?.request === request && same(body, draft) && !saveTimer && !validationError(false);
    try {
      return await request;
    } catch (error) {
      if (current() && root.isConnected && !focus) toast("启动配置未保存，" + error.message);
      throw error;
    } finally {
      if (saving?.request === request) saving = null;
    }
  }

  const ready = load();
  root.applyAssistantJvm = async tokens => {
    await ready;
    if (!root.isConnected) throw new Error("启动页面已切换，请重试");
    const previous = draft.jvm_args;
    const {args, count} = mergeAssistantJvm(previous, tokens);
    if (!count) return 0;
    const issue = validationError(false);
    if (issue) throw new Error(issue);
    draft.jvm_args = args;
    paintJvmChips();
    try {
      await persist(true);
    } catch (error) {
      if (draft.jvm_args === args) {
        draft.jvm_args = previous;
        paintJvmChips();
      }
      throw error;
    }
    return count;
  };
  await ready;
  if (!root.isConnected) return;
  // The hotbar replaces #content via history.replaceState, without a hashchange.
  // Detach just this page's polling and flush edits. The server keeps downloading.
  const visibility = () => document.hidden ? flush() : refreshStatus();
  const observer = new MutationObserver(() => {
    if (root.isConnected) return;
    observer.disconnect();
    window.removeEventListener("pagehide", flush);
    document.removeEventListener("visibilitychange", visibility);
    pickerRequest?.abort();
    clearTimeout(timer);
    diagnostics.close();
    flush();
  });
  observer.observe(root.parentNode, {childList:true});
  observer.observe(document.querySelector("#app"), {childList:true});
  window.addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", visibility);
}
