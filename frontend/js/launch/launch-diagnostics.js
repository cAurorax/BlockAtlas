import {createLogViewer} from './launch-log.js';
import {esc} from './launch-fields.js';

// One viewer and one failure notification history per mounted launch page.
export function createDiagnostics({api, toast, chooseNative}) {
  const logViewer = createLogViewer();
  let shownFailureStamp = sessionStorage.getItem("atlas.launch.failure") || "";

  /// A crash is announced once per failure stamp, with two next steps.
  function announceFailure(failure) {
    if (!(failure?.log || failure?.path) || failure.stamp === shownFailureStamp) return;
    shownFailureStamp = failure.stamp;
    sessionStorage.setItem("atlas.launch.failure", failure.stamp);
    if (!document.querySelector('#modal[open] #lv-log-wrap')) showFailureDialog(failure);
  }

  function showFailureDialog(failure) {
    const path = failure.log || failure.path;
    const dialog = document.createElement("dialog");
    dialog.className = "launch-failure";
    dialog.innerHTML = `<header><h2>游戏启动失败</h2></header>
      <p>游戏进程已退出${failure.exit_code != null ? `（退出码 ${esc(failure.exit_code)}）` : ""}。日志已自动保存到：</p>
      <p class="launch-failure-path"><code>${esc(path)}</code></p>
      <div class="launch-failure-actions">
        <button type="button" data-open>查看日志</button>
        <button type="button" class="ghost" data-reveal>在文件夹中显示</button>
        <button type="button" class="ghost" data-close>关闭</button>
      </div>`;
    document.body.appendChild(dialog);
    const close = () => {
      dialog.close();
      dialog.remove();
    };
    dialog.querySelector("[data-close]").onclick = close;
    dialog.querySelector("[data-open]").onclick = () => {
      close();
      logViewer.open();
    };
    dialog.querySelector("[data-reveal]").onclick = async () => {
      try {
        await api("/launch/logs/reveal", { method: "POST", body: { path } });
        close();
      } catch (error) {
        toast(error.message);
      }
    };
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      close();
    });
    dialog.showModal();
  }

  async function exportLog(button) {
    button.disabled = true;
    const original = button.textContent;
    try {
      const result = await chooseNative("/launch/logs/export", button);
      if (result.cancelled) return;
      toast(`日志已导出到 ${result.path}`);
    } catch (error) {
      if (/仅支持 Windows|无法打开文件选择器|不支持/.test(error.message)) {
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

  return {
    announceFailure,
    exportLog,
    open: () => logViewer.open(),
    close: () => logViewer.close(),
    refresh: () => logViewer.refresh(),
  };
}
