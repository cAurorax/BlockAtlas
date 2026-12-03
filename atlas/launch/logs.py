"""Whitelist for log files chosen through the native Open dialog."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi import HTTPException

from . import spec


_PICKED: dict[str, float] = {}
_PICK_LOCK = threading.Lock()
PICK_TTL = 1800.0


def remember_picked(path: Path) -> None:
    now_ts = time.time()
    with _PICK_LOCK:
        for key, stamp in list(_PICKED.items()):
            if now_ts - stamp > PICK_TTL:
                _PICKED.pop(key, None)
        _PICKED[str(path)] = now_ts


def picked_recently(path: Path) -> bool:
    with _PICK_LOCK:
        return str(path) in _PICKED


def allowed_log_path(raw: str) -> Path:
    """Validate a server-side path selected through the native dialog."""
    candidate = Path(raw).expanduser().resolve()
    if not candidate.is_file():
        raise HTTPException(404, "日志文件不存在")
    if candidate.suffix.lower() not in (".log", ".txt"):
        raise HTTPException(422, "请选择 .log 或 .txt 日志文件")
    if candidate.stat().st_size > 4 * 1024 * 1024:
        raise HTTPException(413, "日志文件不能超过 4 MB")
    logs = (spec.minecraft_dir() / "logs").resolve()
    if logs != candidate and logs not in candidate.parents and not picked_recently(candidate):
        raise HTTPException(403, "请通过「选择日志」按钮挑选文件")
    return candidate
