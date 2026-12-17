"""Machine-local cache of replaceable, public Modrinth responses only."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections import Counter, OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

MB = 1024 * 1024
DEFAULT_MB = 300
# Version lists include file hashes and dependencies. Never serve them stale.
FRESH_SECONDS = {"icon": 86400, "preview": 43200, "project": 1800, "search": 120, "versions": 60, "manifest": 2592000}


@dataclass(frozen=True)
class Content:
    data: bytes
    mime: str = "application/json"


class ResourceCache:
    """RAM holds a small subset of the disk LRU. Upstream I/O never holds the DB lock."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self._memory_db = None if path else sqlite3.connect(":memory:", check_same_thread=False)
        self._lock = threading.RLock()
        self._ram = OrderedDict()
        self._ram_bytes = 0
        self._pending = {}
        self._refreshes = {}
        self._workers = ThreadPoolExecutor(max_workers=3, thread_name_prefix="catalog-refresh")
        self._backoff = {}
        self._metrics = Counter()
        self.ttl = FRESH_SECONDS.copy()
        with self._db() as c:
            c.executescript("""
                PRAGMA auto_vacuum=FULL;
                CREATE TABLE IF NOT EXISTS entries (
                    key BLOB PRIMARY KEY, category TEXT NOT NULL, updated REAL, touched INTEGER,
                    mime TEXT NOT NULL, size INTEGER NOT NULL, data BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS lru ON entries(touched);
                CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, limit_mb INTEGER NOT NULL);
            """)
            c.execute("INSERT OR IGNORE INTO settings VALUES(1,?)", (DEFAULT_MB,))
            self._limit = c.execute("SELECT limit_mb FROM settings WHERE id=1").fetchone()[0] * MB

    @contextmanager
    def _db(self):
        # Avoid keeping a file handle open across Windows profile switches and tests.
        c = self._memory_db or sqlite3.connect(self.path, timeout=5)
        try:
            with c:
                yield c
        finally:
            if not self._memory_db:
                c.close()

    @staticmethod
    def _key(category, source):
        return hashlib.sha256((category + "\0" + source).encode()).digest()

    def _drop_ram(self, key):
        previous = self._ram.pop(key, None)
        if previous:
            self._ram_bytes -= len(previous[1].data)

    def _remember(self, key, updated, value):
        self._drop_ram(key)
        self._ram[key] = (updated, value)
        self._ram_bytes += len(value.data)
        while self._ram_bytes > min(16 * MB, self._limit) or len(self._ram) > 512:
            self._drop_ram(next(iter(self._ram)))

    def _evict(self, c):
        total, count = c.execute("SELECT COALESCE(SUM(size),0),COUNT(*) FROM entries").fetchone()
        if total <= self._limit and count <= 20000:
            return
        victims = []
        for key, size in c.execute("SELECT key,size FROM entries ORDER BY touched"):
            self._drop_ram(key)
            self._backoff.pop(key, None)
            victims.append((key,))
            total -= size
            count -= 1
            if total <= self._limit and count <= 20000:
                break
        c.executemany("DELETE FROM entries WHERE key=?", victims)

    def _store(self, key, category, value):
        size = len(value.data)
        now = time.time()
        with self._db() as c:
            if size > self._limit:
                c.execute("DELETE FROM entries WHERE key=?", (key,))
                self._drop_ram(key)
                return
            c.execute("INSERT OR REPLACE INTO entries VALUES(?,?,?,?,?,?,?)",
                      (key, category, now, time.time_ns(), value.mime, size, value.data))
            self._evict(c)
        self._remember(key, now, value)

    def _read(self, key, category):
        with self._db() as c:
            if key in self._ram:
                updated, value = self._ram[key]
                layer = "memory"
                self._ram.move_to_end(key)
            else:
                row = c.execute("SELECT updated,data,mime FROM entries WHERE key=?", (key,)).fetchone()
                if not row:
                    return None, False
                updated, value = row[0], Content(row[1], row[2])
                layer = "disk"
                self._remember(key, updated, value)
            stale = time.time() - updated >= self.ttl[category]
            if stale and category in ("versions", "manifest"):
                return None, False
            self._metrics[layer] += 1
            c.execute("UPDATE entries SET touched=? WHERE key=?", (time.time_ns(), key))
            return value, stale

    def _load(self, key, category, load, future, refresh):
        try:
            value = load()
            with self._lock:
                # Clearing detaches pending loads. An older job cannot refill the cache.
                if self._pending.get(key) is future:
                    try:
                        self._store(key, category, value)
                    except sqlite3.Error:
                        self._metrics["write_errors"] += 1
                    self._backoff.pop(key, None)
                    if refresh:
                        self._metrics["refreshes"] += 1
            future.set_result(value)
        except Exception as exc:
            with self._lock:
                if refresh and self._pending.get(key) is future:
                    self._backoff[key] = time.monotonic() + 60
            future.set_exception(exc)
        finally:
            with self._lock:
                if self._pending.get(key) is future:
                    del self._pending[key]

    def get(self, category, source, load):
        """Coalesce concurrent misses and revalidate expired public content asynchronously."""
        key = self._key(category, source)
        with self._lock:
            try:
                value, stale = self._read(key, category)
            except sqlite3.Error:
                value, stale = None, False
            future = self._pending.get(key)
            if value:
                if (stale and not future and len(self._pending) < 32
                        and self._backoff.get(key, 0) < time.monotonic()):
                    self._pending[key] = future = Future()
                    job = self._workers.submit(self._load, key, category, load, future, True)
                    self._refreshes[job] = (category, time.time())
                    job.add_done_callback(self._finish_refresh)
                return value
            owner = future is None
            if owner:
                self._metrics["misses"] += 1
                self._pending[key] = future = Future()
            else:
                self._metrics["joined"] += 1
        if owner:
            self._load(key, category, load, future, False)
        return future.result()

    def _finish_refresh(self, job):
        with self._lock:
            self._refreshes.pop(job, None)

    def active_refreshes(self):
        """Only background refreshes, never foreground misses or URL / search keys."""
        with self._lock:
            return [(category, submitted, job.running())
                    for job, (category, submitted) in self._refreshes.items() if not job.done()]

    def json(self, category, source, load):
        def encode():
            return Content(json.dumps(load(), ensure_ascii=False, separators=(",", ":")).encode())
        return json.loads(self.get(category, source, encode).data)

    def recent(self, category, source):
        """Optional hint for search cards. Never query the disk or the network per row."""
        with self._lock:
            entry = self._ram.get(self._key(category, source))
            if entry and time.time() - entry[0] < self.ttl[category]:
                return json.loads(entry[1].data)
        return None

    def stats(self):
        with self._lock, self._db() as c:
            rows = c.execute("SELECT category,COUNT(*),SUM(size) FROM entries GROUP BY category")
            groups = {k: {"count": n, "bytes": size} for k, n, size in rows}
            return {
                "limit_mb": self._limit // MB, "used_bytes": sum(x["bytes"] for x in groups.values()),
                "memory_bytes": self._ram_bytes, "groups": groups,
                "memory_hits": self._metrics["memory"], "disk_hits": self._metrics["disk"],
                "misses": self._metrics["misses"], "refreshes": self._metrics["refreshes"],
            }

    def resize(self, limit_mb):
        with self._lock, self._db() as c:
            c.execute("UPDATE settings SET limit_mb=? WHERE id=1", (limit_mb,))
            self._limit = limit_mb * MB
            self._evict(c)

    def clear(self):
        with self._lock, self._db() as c:
            c.execute("DELETE FROM entries")
            self._ram.clear()
            self._ram_bytes = 0
            self._pending.clear()
            self._backoff.clear()
            self._metrics.clear()
