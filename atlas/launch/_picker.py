"""Isolated native Windows common dialog host, run with Python -I."""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path


def main(mode: str, directory: str, filename: str) -> None:
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        user32.SetProcessDPIAware()

    from tkinter import Tk, filedialog

    # The default install directory often doesn't exist on first launch.
    path = Path(directory)
    folder = next((p for p in (path, *path.parents) if p.is_dir()), Path.home())
    owner = Tk()
    owner.title("Block Atlas")
    owner.geometry("1x1")
    owner.attributes("-alpha", 0, "-topmost", True, "-toolwindow", True)
    owner.update()
    options = {"parent": owner, "initialdir": str(folder)}
    try:
        if mode == "directory":
            chosen = filedialog.askdirectory(**options, title="选择 Minecraft 安装目录", mustexist=True)
        else:
            options["filetypes"] = [("日志文件", "*.log"), ("文本文件", "*.txt"), ("所有文件", "*.*")]
            if mode == "save":
                chosen = filedialog.asksaveasfilename(
                    **options, title="导出启动日志", initialfile=filename, defaultextension=".log"
                )
            else:
                chosen = filedialog.askopenfilename(**options, title="选择启动日志")
    finally:
        owner.destroy()
    if chosen:
        sys.stdout.buffer.write(str(Path(chosen)).encode("utf-8"))


if __name__ == "__main__":
    main(*sys.argv[1:])
