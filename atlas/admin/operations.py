"""Per-application telemetry. Store bounded aggregates only, never individual requests."""
import asyncio
import logging
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from threading import Lock

from fastapi import Depends, Query, Request

from backend.database.migrations import enable_wal, schema

_monitor = ContextVar("atlas_monitor", default=None)
_player = ContextVar("usage_player", default=None)
_ZONE = timezone(timedelta(hours=8))
log = logging.getLogger(__name__)


def current_monitor():
    return _monitor.get()


def _owner(user):
    # Numeric ids can be reused after deleting an account.
    return sha256(f"{user['id']}:{user['created_at']}:{user['username']}".encode()).hexdigest()


def measured_user(current):
    # Bind in the request task, before FastAPI copies its context to workers.
    async def authenticated(request: Request, user=Depends(current)):
        source = "game" if request.url.path == "/api/pack/game-chat/send" else "app"
        token = _player.set((_owner(user), source))
        try:
            yield user
        finally:
            _player.reset(token)
    return authenticated


def _day():
    return datetime.fromtimestamp(time.time(), _ZONE).date()


@contextmanager
def bind_monitor(monitor):
    token = _monitor.set(monitor)
    try:
        yield
    finally:
        _monitor.reset(token)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


# Counts of observations distinguish zero from missing provider usage.
_FIELDS = ("calls", "failed", "client_errors", "elapsed_ms", "input_tokens",
           "output_tokens", "cached_tokens", "input_known", "output_known", "cached_known")
_COLUMNS = ", ".join(_FIELDS)
_SUMS = ", ".join(f"SUM({k}) AS {k}" for k in _FIELDS)
_UPSERT = ", ".join(f"{k}={k}+excluded.{k}" for k in _FIELDS)
_PREFIX = "/api/admin/operations"


def _metrics(row):
    result = {key: row[key] or 0 for key in _FIELDS}
    result["mean_ms"] = round(result.pop("elapsed_ms") / result["calls"], 1) if result["calls"] else None
    for name in ("input", "output", "cached"):
        if not result[name + "_known"]:
            result[name + "_tokens"] = None
    return result


class Monitor:
    def __init__(self, path):
        self.path = path
        self._pending = {}
        self._players = {}
        self._lock = Lock()
        self._writer = Lock()
        self.active = 0
        with closing(sqlite3.connect(path)) as db:
            enable_wal(db)
            schema(db, "operations", 1, f"""
                CREATE TABLE totals(
                    minute INTEGER NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL, detail TEXT NOT NULL,
                    {', '.join(k + ' INTEGER NOT NULL' for k in _FIELDS)},
                    PRIMARY KEY(minute, kind, label, detail)
                ) WITHOUT ROWID;
            """)
            schema(db, "operations", 2, f"""
                CREATE TABLE player_usage(
                    owner TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
                    model TEXT NOT NULL, purpose TEXT NOT NULL,
                    {', '.join(k + ' INTEGER NOT NULL' for k in _FIELDS)},
                    PRIMARY KEY(owner,day,source,model,purpose)
                ) WITHOUT ROWID;
                CREATE INDEX player_usage_expiry ON player_usage(day);
            """)
        self.flush()

    def _count(self, kind, label, detail, values):
        key = (int(time.time()) // 60, kind, label, detail)
        with self._lock:
            self._add(self._pending, key, values)
            if kind == "usage" and (player := _player.get()):
                owner, source = player
                self._add(self._players, (owner, _day().isoformat(), source, label, detail), values)

    @staticmethod
    def _add(target, key, values):
        existing = target.setdefault(key, [0] * len(_FIELDS))
        for index, value in enumerate(values):
            existing[index] += value

    def record_ai(self, *, model, purpose, success, elapsed_ms, input_tokens=None,
                  output_tokens=None, cached_tokens=None):
        model = str(model).strip()
        if not re.fullmatch(r"[\w./:@+-]{1,100}", model) or "://" in model or model.startswith(("sk-", "AIza")):
            model = "未标明模型"
        tokens = (input_tokens, output_tokens, cached_tokens)
        self._count("usage", model, purpose, (
            1, int(not success), 0, round(elapsed_ms), *(n or 0 for n in tokens),
            *(int(n is not None) for n in tokens),
        ))

    def record_api(self, method, route, status, elapsed_ms):
        if method not in {"GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"}:
            method = "OTHER"
        self._count("api", route, method, (1, int(status >= 400), int(400 <= status < 500), round(elapsed_ms)))

    def flush(self):
        # Never hold the request lock across disk I/O. Failed transactions are retried.
        with self._writer:
            with self._lock:
                pending, self._pending = self._pending, {}
                players, self._players = self._players, {}
            cutoff = int(time.time()) // 60 - 7 * 1440 + 1
            oldest = (_day() - timedelta(days=29)).isoformat()
            try:
                with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                    db.execute("DELETE FROM totals WHERE minute < ?", (cutoff,))
                    db.executemany(
                        f"INSERT INTO totals(minute,kind,label,detail,{_COLUMNS}) "
                        f"VALUES({','.join('?' for _ in range(len(_FIELDS)+4))}) "
                        f"ON CONFLICT DO UPDATE SET {_UPSERT}",
                        [(*key, *values) for key, values in pending.items() if key[0] >= cutoff],
                    )
                    db.execute("DELETE FROM player_usage WHERE day < ?", (oldest,))
                    db.executemany(
                        f"INSERT INTO player_usage(owner,day,source,model,purpose,{_COLUMNS}) "
                        f"VALUES({','.join('?' for _ in range(len(_FIELDS)+5))}) "
                        f"ON CONFLICT DO UPDATE SET {_UPSERT}",
                        [(*key, *values) for key, values in players.items() if key[1] >= oldest],
                    )
            except sqlite3.Error:
                with self._lock:
                    for key, values in pending.items():
                        if key[0] >= cutoff:
                            self._add(self._pending, key, values)
                    for key, values in players.items():
                        if key[1] >= oldest:
                            self._add(self._players, key, values)
                raise

    def personal_usage(self, user, days):
        self.flush()
        today = _day()
        dates = [(today - timedelta(days=i)).isoformat() for i in reversed(range(days))]
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""SELECT * FROM player_usage WHERE owner=? AND day BETWEEN ? AND ?
                                 ORDER BY day, calls DESC, model, purpose""", (_owner(user), dates[0], dates[-1]))
            items = [dict(day=r["day"], source=r["source"], model=r["model"], purpose=r["purpose"],
                          **_metrics(r)) for r in rows]
            since = db.execute("""SELECT date(applied_at,'+8 hours') FROM schema_versions
                                  WHERE component='operations' AND version=2""").fetchone()[0]
        return {"dates": dates, "since": since, "items": items}

    def snapshot(self, kind, hours):
        self.flush()
        now = int(time.time())
        start = now // 60 - hours * 60 + 1
        step = {1: 5, 24: 60, 168: 1440}[hours]
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            query = "FROM totals WHERE kind=? AND minute BETWEEN ? AND ?"
            args = (kind, start, now // 60)
            total = _metrics(db.execute(f"SELECT {_SUMS} {query}", args).fetchone())
            rows = [dict(label=r["label"], detail=r["detail"], **_metrics(r)) for r in db.execute(
                f"SELECT label,detail,{_SUMS} {query} GROUP BY label,detail ORDER BY calls DESC,label,detail", args)]
            buckets = dict(db.execute(f"SELECT (minute-?)/?, SUM(calls) {query} GROUP BY 1", (start, step, *args)))
        return {"hours": hours, "updated_at": _iso(now), "total": total, "items": rows,
                "series": [{"start": _iso((start + i * step) * 60), "calls": buckets.get(i, 0)}
                           for i in range(hours * 60 // step)]}


class MetricsMiddleware:
    def __init__(self, app, monitor):
        self.app = app
        self.monitor = monitor

    async def _persist(self):
        try:
            await asyncio.to_thread(self.monitor.flush)
        except sqlite3.Error:
            log.warning("Could not persist operations aggregates; will retry")

    async def _timer(self):
        while True:
            await asyncio.sleep(30)
            await self._persist()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            task = asyncio.create_task(self._timer())
            try:
                return await self.app(scope, receive, send)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await self._persist()

        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path.startswith(_PREFIX + "/"):
            return await self.app(scope, receive, send)

        status = 500
        started = time.monotonic()

        async def track(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        with bind_monitor(self.monitor):
            self.monitor.active += 1
            try:
                await self.app(scope, receive, track)
            except Exception:
                status = 500
                raise
            finally:
                self.monitor.active -= 1
                route = getattr(scope.get("route"), "path", None) or "未匹配路由"
                self.monitor.record_api(scope["method"], route, status, (time.monotonic() - started) * 1000)


def register_operations(app, db, admin, current):
    from fastapi import APIRouter, HTTPException

    from .ops_sources import SystemSources

    sources = SystemSources(app)
    monitor = Monitor(db.path.parent / "operations.sqlite3")
    app.state.operations = monitor
    app.add_middleware(MetricsMiddleware, monitor=monitor)

    @app.get("/api/me/ai/usage")
    def my_usage(days: int = Query(7), user=Depends(current)):
        if days not in (1, 7, 30):
            raise HTTPException(422, "可选范围为今天、最近 7 天或最近 30 天")
        return monitor.personal_usage(user, days)

    router = APIRouter(prefix=_PREFIX, tags=["operations"], dependencies=[Depends(admin)])

    @router.get("/server")
    def server():
        return dict(sources.server(), active=monitor.active, updated_at=_iso(time.time()))

    @router.get("/tasks")
    def tasks():
        return dict(sources.tasks(), updated_at=_iso(time.time()))

    @router.get("/{kind}")
    def stats(kind: str, hours: int = Query(24)):
        if kind not in ("api", "usage"):
            raise HTTPException(404, "未知统计项目")
        if hours not in (1, 24, 168):
            raise HTTPException(422, "可选范围为 1、24 或 168 小时")
        return monitor.snapshot(kind, hours)

    app.include_router(router)
