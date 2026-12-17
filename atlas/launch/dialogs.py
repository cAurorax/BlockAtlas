"""Native Windows file dialogs (DPI-aware) and export naming."""
from __future__ import annotations

import asyncio
import ctypes
import os
import re
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, Request


async def choose_for_request(request: Request, choose, *args) -> str:
    """Close the picker when its tab navigates away or cancels the request."""
    abort = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(choose, *args, abort=abort))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            if not task.done() and await request.is_disconnected():
                abort.set()
        return task.result()
    finally:
        abort.set()


def _dialog_visible(pid: int) -> bool:
    """Look for a *visible dialog* belonging to our picker, not its hidden owner."""
    user32 = ctypes.windll.user32
    found = False

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        nonlocal found
        owner = wintypes.DWORD()
        handle = wintypes.HWND(hwnd)
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(handle):
            name = ctypes.create_unicode_buffer(32)
            user32.GetClassNameW(handle, name, len(name))
            if name.value == "#32770":
                user32.SetForegroundWindow(handle)
                found = True
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found


def _pick(mode: str, initial: Path, filename: str = "", abort: threading.Event | None = None) -> str:
    if os.name != "nt":
        raise HTTPException(501, "原生文件选择器仅支持 Windows")
    # The venv launcher spawns a second Python process. Start its base interpreter
    # directly so that both the window check and cancellation target the real PID.
    args = [getattr(sys, "_base_executable", sys.executable), "-I", "-B",
            str(Path(__file__).with_name("_picker.py")), mode, str(initial), filename]
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as child:
            start = time.monotonic()
            visible = False
            try:
                while True:
                    if abort and abort.is_set():
                        return ""
                    try:
                        path, _ = child.communicate(timeout=0.25 if visible else 0.08)
                        if child.returncode:
                            raise HTTPException(503, "无法打开文件选择器，请检查 Python 的 Tcl/Tk 组件")
                        return path.decode("utf-8")
                    except subprocess.TimeoutExpired:
                        visible = visible or _dialog_visible(child.pid)
                        elapsed = time.monotonic() - start
                        if not visible and elapsed >= 8:
                            raise HTTPException(503, "无法打开文件选择器，请重试或手动输入路径")
                        if elapsed >= 600:
                            raise HTTPException(408, "选择超时，请重新选择")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()
    except OSError as exc:
        raise HTTPException(503, "无法打开文件选择器，请重试或手动输入路径") from exc


def choose_save_path(initial: Path, filename: str, *, abort=None) -> str:
    return _pick("save", initial, filename, abort)


def choose_install_directory(initial: Path, *, abort=None) -> str:
    return _pick("directory", initial, abort=abort)


def choose_open_path(initial: Path, *, abort=None) -> str:
    return _pick("open", initial, abort=abort)


def export_filename(source: Path) -> str:
    """Default export name: source label + local export time.

    ``blockatlas-launch-20261202-061337.log`` exports as
    ``blockatlas-launch-<now>.log`` so repeated exports never collide, while
    the failure copy keeps its label.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = source.suffix.lower() if source.suffix.lower() in (".log", ".txt") else ".log"
    stem = re.sub(r"-\d{8}-\d{6}(?:-\d{6})?$", "", source.stem) or "blockatlas-launch"
    return f"{stem}-{stamp}{suffix}"


def reveal_in_explorer(path: Path) -> None:
    if os.name != "nt":
        raise HTTPException(501, "仅支持在 Windows 资源管理器中定位")
    try:
        subprocess.Popen(["explorer", f"/select,{path}"])
    except OSError as exc:
        raise HTTPException(503, f"无法打开资源管理器：{exc}") from exc
