"""Native log picks and short-lived, player-scoped assistant attachments."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from pathlib import Path

from fastapi import HTTPException

from . import log_analysis, spec

_PICKED: dict[str, float] = {}
_PICK_LOCK = threading.Lock()
PICK_TTL = 1800.0
MAX_LOG = 4 * 1024 * 1024


def remember_picked(path: Path) -> None:
    now_ts = time.time()
    with _PICK_LOCK:
        for key, stamp in list(_PICKED.items()):
            if now_ts - stamp > PICK_TTL:
                _PICKED.pop(key, None)
        _PICKED[str(path)] = now_ts


def picked_recently(path: Path) -> bool:
    with _PICK_LOCK:
        return time.time() - _PICKED.get(str(path), 0) <= PICK_TTL


def allowed_log_path(raw: str) -> Path:
    """Validate a server-side path selected through the native dialog."""
    candidate = Path(raw).expanduser().resolve()
    if not candidate.is_file():
        raise HTTPException(404, "日志文件不存在")
    if candidate.suffix.lower() not in (".log", ".txt"):
        raise HTTPException(422, "请选择 .log 或 .txt 日志文件")
    if candidate.stat().st_size > MAX_LOG:
        raise HTTPException(413, "日志文件不能超过 4 MB")
    logs = (spec.minecraft_dir() / "logs").resolve()
    if logs != candidate and logs not in candidate.parents and not picked_recently(candidate):
        raise HTTPException(403, "请通过「选择日志」按钮挑选文件")
    return candidate


class LogAttachments:
    """A send may reference only a log snapshot explicitly attached by this user.

    Keep a bounded cache of the redacted evidence, never the raw file. A new
    launch (including reuse of latest.log) cannot change the selected snapshot.
    """
    def __init__(self):
        self._items = {}
        self._lock = threading.Lock()

    def attach(self, uid, root, name, stream, exit_code=None):
        name = Path(name.replace("\\", "/")).name
        if Path(name).suffix.lower() not in (".log", ".txt"):
            raise HTTPException(422, "请选择 .log 或 .txt 日志文件")
        raw = stream.read(MAX_LOG + 1)
        if len(raw) > MAX_LOG:
            raise HTTPException(413, "日志文件不能超过 4 MB")
        text = raw.decode("utf-8", errors="replace")
        parsed = log_analysis.parse(text)
        if not parsed.blocks:
            raise HTTPException(422, "没有找到启动日志内容，请换一个文件")
        evidence = log_analysis.build_evidence(text, parsed=parsed, root=root, exit_code=exit_code)
        item = {"name": name[:200], "size": len(raw), "lines": parsed.line_count,
                "sha256": hashlib.sha256(raw).hexdigest()[:12]}
        return self._store(uid, root, item, evidence)

    def attach_selection(self, uid, root, path, numbers, digest):
        """Keep only selected, redacted lines and reject stale selections."""
        wanted = set(numbers)
        if not wanted or min(wanted) < 1 or len(wanted) > 80:
            raise HTTPException(422, "请选择 1 至 80 行日志")
        rows = {}
        player = ""
        try:
            with path.open(encoding="utf-8", errors="replace") as stream:
                for n, line in enumerate(stream, 1):
                    line = line.rstrip("\r\n")
                    if n <= 16 and line.startswith("username="):
                        player = line[9:].strip()
                    if n in wanted:
                        rows[n] = line
                    if len(rows) == len(wanted) and n >= 16:
                        break
        except OSError:
            raise HTTPException(409, "日志读取失败，请刷新后重新选取") from None

        raw = "\n".join(rows.values()).encode("utf-8")
        if len(rows) != len(wanted) or hashlib.sha256(raw).hexdigest() != digest:
            raise HTTPException(409, "日志内容已更新，请刷新后重新选取")
        if not raw.strip():
            raise HTTPException(422, "选中的日志为空，请重新选择")
        if len(raw) > 12288:
            raise HTTPException(413, "选中内容超过 12 KB，请减少选取的行数")
        selected = []
        for number, line in rows.items():
            clean = log_analysis.redact(log_analysis.ANSI_RE.sub("", line), root)
            selected.append({"n": number, "text": log_analysis.redact_player(clean, player)})
        if len(rows) == 1:
            label = f"第 {min(rows)} 行"
        elif max(rows) - min(rows) + 1 == len(rows):
            label = f"第 {min(rows)}–{max(rows)} 行"
        else:
            label = f"已选 {len(rows)} 行（不连续）"
        item = {"name": label, "size": len(raw), "lines": len(rows), "sha256": digest[:12]}
        return self._store(uid, root, item, {"path": "", "selected_lines": selected})

    def _store(self, uid, root, item, evidence):
        token = secrets.token_hex(24)
        with self._lock:
            now = time.monotonic()
            while self._items:
                oldest = next(iter(self._items))
                if len(self._items) < 128 and self._items[oldest][0] > now:
                    break
                self._items.pop(oldest)
            self._items[token] = (now + PICK_TTL, uid, root, item, evidence)
        return {**item, "token": token}

    def read(self, uid, token):
        from . import runtime
        with self._lock:
            entry = self._items.get(token)
        if not entry or entry[1] != uid or entry[0] <= time.monotonic():
            raise HTTPException(409, "日志引用已失效，请重新选择")
        with spec.launch_lock:
            runtime.require_installed()
            if entry[2] != spec.minecraft_dir():
                raise HTTPException(409, "游戏目录已切换，请重新选择日志")
        return entry[3], entry[4]
