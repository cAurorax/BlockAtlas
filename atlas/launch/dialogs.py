"""Native Windows file dialogs (DPI-aware) and export naming."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


# WinForms dialogs are bitmap-stretched on high-DPI displays unless the host
# process declares awareness *before* creating any window.  PowerShell is
# DPI-unaware by default, which is what made the picker look blurry.
DPI_BOOTSTRAP = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$sig='[DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware();"
    "[DllImport(\"user32.dll\", SetLastError=true)] public static extern bool "
    "SetProcessDpiAwarenessContext(System.IntPtr value);';"
    "Add-Type -MemberDefinition $sig -Name Dpi -Namespace Win32;"
    "try{[Win32.Dpi]::SetProcessDpiAwarenessContext([IntPtr](-4))|Out-Null}catch{};"
    "try{[Win32.Dpi]::SetProcessDPIAware()|Out-Null}catch{};"
    "Add-Type -AssemblyName System.Windows.Forms;"
    "[System.Windows.Forms.Application]::EnableVisualStyles();"
    "[System.Windows.Forms.Application]::SetCompatibleTextRenderingDefault($false);"
)


def _powershell(script: str, timeout: float = 600) -> str:
    if os.name != "nt":
        raise HTTPException(501, "原生文件选择器仅支持 Windows")
    exe = shutil.which("powershell") or shutil.which("pwsh")
    if not exe:
        raise HTTPException(501, "未找到 PowerShell，无法打开文件选择器")
    try:
        done = subprocess.run(
            [exe, "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-Command", DPI_BOOTSTRAP + script],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, f"无法打开文件选择器：{exc}") from exc
    return (done.stdout or "").strip()


def choose_save_path(initial: Path, filename: str) -> str:
    script = (
        "$d=New-Object System.Windows.Forms.SaveFileDialog;"
        f"$d.InitialDirectory={_ps_quote(str(initial))};"
        f"$d.FileName={_ps_quote(filename)};"
        "$d.Filter='日志文件 (*.log)|*.log|文本文件 (*.txt)|*.txt|所有文件 (*.*)|*.*';"
        "$d.OverwritePrompt=$true;"
        "$d.RestoreDirectory=$true;"
        "if($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){"
        "[Console]::Out.Write($d.FileName)}"
    )
    return _powershell(script)


def choose_open_path(initial: Path) -> str:
    script = (
        "$d=New-Object System.Windows.Forms.OpenFileDialog;"
        f"$d.InitialDirectory={_ps_quote(str(initial))};"
        "$d.Filter='日志文件 (*.log)|*.log|文本文件 (*.txt)|*.txt|所有文件 (*.*)|*.*';"
        "$d.RestoreDirectory=$true;"
        "if($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){"
        "[Console]::Out.Write($d.FileName)}"
    )
    return _powershell(script)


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
