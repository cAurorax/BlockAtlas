"""Read-only, process-local operating data for the administrator dashboard."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime

from atlas.resources.cache import MB
from backend.auth.security import now

try:
    import psutil
except ImportError:  # Older installations can still serve requests during an upgrade.
    psutil = None


_JOB_LABELS = {"install": "游戏安装", "sync": "资源目录同步"}
_STATUSES = {"running", "paused", "cancelling", "cancelled", "interrupted", "failed", "success"}
_CACHE_LABELS = {"icon": "图标", "preview": "预览图", "project": "资源介绍", "search": "搜索结果"}
_UNAVAILABLE = {"used_bytes": None, "total_bytes": None}


def _memory():
    if psutil is not None:
        try:
            memory = psutil.virtual_memory()
            return {"used_bytes": memory.total - memory.available, "total_bytes": memory.total}
        except (psutil.Error, OSError, NotImplementedError):
            pass
    return _UNAVAILABLE.copy()


def _open_readonly(path):
    # A failed probe must never create an empty database or wait for a long write.
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.1)


def _database(path):
    try:
        with closing(_open_readonly(path)) as c:
            c.execute("SELECT 1 FROM users LIMIT 1").fetchone()
            # Logical database size includes committed pages still in the WAL.
            pages = c.execute("PRAGMA page_count").fetchone()[0]
            size = c.execute("PRAGMA page_size").fetchone()[0]
            return {"ok": True, "size_bytes": pages * size}
    except (OSError, sqlite3.Error):
        return {"ok": False, "size_bytes": None}


def _cache(cache):
    try:
        stats = cache.stats()
    except (OSError, sqlite3.Error):
        return None
    return {
        "used_bytes": stats["used_bytes"],
        "limit_bytes": stats["limit_mb"] * MB,
        "entries": sum(group["count"] for group in stats["groups"].values()),
        "hits": stats["disk_hits"] + stats["memory_hits"],
        "misses": stats["misses"],
        "refreshes": stats["refreshes"],
    }


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None:
            return stamp.astimezone(UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _job(kind, status, summary, started_at, finished_at=None, progress=None):
    return {
        "kind": kind, "status": status, "summary": summary,
        "started_at": started_at, "finished_at": finished_at, "progress": progress,
    }


def _launcher_jobs(path):
    # Details, download URLs, task parameters and error text may contain private data.
    with closing(_open_readonly(path)) as c:
        rows = c.execute("""
            SELECT kind, status, snapshot FROM launch_tasks
            ORDER BY status IN ('running','paused','cancelling') DESC, rowid DESC LIMIT 30
        """).fetchall()
    for kind, status, raw in rows:
        if kind not in _JOB_LABELS or status not in _STATUSES:
            continue
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        progress = data.get("percent")
        if type(progress) not in (int, float) or not 0 <= progress <= 100:
            progress = None
        yield _job(kind, status, _JOB_LABELS[kind], _timestamp(data.get("started_at")),
                   _timestamp(data.get("finished_at")), progress)


class SystemSources:
    """No background sampler. CPU is the process share of all logical processors."""

    def __init__(self, app):
        self.state = app.state
        self.started_at = now()
        self._started = time.monotonic()
        self._cpu_lock = threading.Lock()
        self._cpu_sample = (self._started, time.process_time())
        self._cpu_percent = None

    def _cpu(self, count):
        with self._cpu_lock:
            wall, cpu = self._cpu_sample
            instant = time.monotonic()
            if instant - wall >= 0.25:
                current = time.process_time()
                value = (current - cpu) * 100 / ((instant - wall) * count)
                self._cpu_percent = round(min(100, max(0, value)), 2)
                self._cpu_sample = instant, current
            return self._cpu_percent

    def server(self):
        path = self.state.db.path
        count = os.cpu_count() or 1
        try:
            space = shutil.disk_usage(path.parent)
            disk = {"used_bytes": space.used, "total_bytes": space.total}
        except OSError:
            disk = _UNAVAILABLE.copy()
        return {
            "mode": self.state.mode,
            "started_at": self.started_at,
            "uptime_seconds": int(time.monotonic() - self._started),
            "cpu_count": count,
            "cpu_percent": self._cpu(count),
            "threads": threading.active_count(),
            "memory": _memory(),
            "disk": disk,
            "database": _database(path),
            "cache": _cache(self.state.resource_cache),
        }

    def tasks(self):
        local = self.state.mode == "standalone"
        items = []
        unavailable = []
        for started, stopping in self.state.active_chat_tasks():
            items.append(_job("chat", "cancelling" if stopping else "running", "AI 流式回复", started))
        for category, submitted, running in self.state.resource_cache.active_refreshes():
            stamp = datetime.fromtimestamp(submitted, UTC).isoformat(timespec="seconds")
            label = _CACHE_LABELS.get(category, "资源") + "缓存刷新"
            items.append(_job("cache", "running" if running else "queued", label, stamp))
        if local:
            try:
                items.extend(_launcher_jobs(self.state.launch_tasks.db.path))
            except (OSError, sqlite3.Error):
                unavailable.append("launcher")
        return {"local_enabled": local, "items": items, "unavailable": unavailable}
