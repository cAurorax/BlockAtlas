"""Durable install/sync history for the single local launcher worker."""
from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid

from fastapi import HTTPException

from backend.auth.security import now
from backend.database.migrations import schema

from . import spec

ACTIVE = {"running", "paused", "cancelling"}
RETRYABLE = {"interrupted", "cancelled", "failed"}


class TaskManager:
    """Only the live worker can pause/resume. Recovery always starts a new attempt."""

    def __init__(self, db):
        self.db = db
        with db.connect() as c:
            schema(c, "tasks", 1, """
                CREATE TABLE IF NOT EXISTS launch_tasks (
                    id TEXT PRIMARY KEY, uid INTEGER NOT NULL, instance_id TEXT NOT NULL
                        REFERENCES game_instances(id),
                    kind TEXT NOT NULL, status TEXT NOT NULL, snapshot TEXT NOT NULL,
                    params TEXT NOT NULL, retry_of TEXT);
                CREATE INDEX IF NOT EXISTS launch_tasks_owner ON launch_tasks(uid,instance_id,kind);
            """)
            for row in c.execute("SELECT id,snapshot FROM launch_tasks WHERE status IN ('running','paused','cancelling')").fetchall():
                data = json.loads(row["snapshot"])
                data.update(status="interrupted", detail="本地服务已重启，请重试", finished_at=now())
                c.execute("UPDATE launch_tasks SET status='interrupted',snapshot=? WHERE id=?",
                          (json.dumps(data), row["id"]))

    def journal(self, uid, kind, *, retry_of=None, **params):
        return TaskJournal(self.db, uid, spec.instance_id(), kind, params, retry_of)

    def list_tasks(self, uid, kind=None, limit=50):
        args = [uid, spec.instance_id()]
        where = "uid=? AND instance_id=?"
        if kind:
            where += " AND kind=?"
            args.append(kind)
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM launch_tasks WHERE " + where + " ORDER BY rowid DESC LIMIT ?",
                             (*args, limit))
            return [dict(json.loads(r["snapshot"]), kind=r["kind"], instance_id=r["instance_id"],
                         retry_of=r["retry_of"], retryable=r["status"] in RETRYABLE) for r in rows]

    def retry_params(self, uid, task_id):
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM launch_tasks WHERE uid=? AND id=? AND instance_id=?",
                            (uid, task_id, spec.instance_id())).fetchone()
        if not row:
            raise HTTPException(404, "当前实例中找不到该任务")
        if row["status"] not in RETRYABLE:
            raise HTTPException(409, "任务不能重试")
        return row["kind"], json.loads(row["params"])

    def snapshot(self, uid, kind, live):
        """Keep existing poll endpoints useful after restarting or switching back."""
        if live["status"] != "idle":
            return live
        previous = self.list_tasks(uid, kind, 1)
        return previous[0] if previous else live


class TaskJournal:
    """Called under each worker's state lock. Never write SQLite for every chunk."""

    def __init__(self, db, uid, instance_id, kind, params, retry_of):
        self.db = db
        self.uid = uid
        self.instance_id = instance_id
        self.kind = kind
        self.params = params
        self.retry_of = retry_of
        self.id = uuid.uuid4().hex
        self.status = None
        self.next_save = 0.0

    def record(self, snapshot):
        status = snapshot["status"]
        if status == self.status and time.monotonic() < self.next_save:
            return
        try:
            with self.db.connect() as c:
                if self.status is None:
                    c.execute("""INSERT INTO launch_tasks(id,uid,instance_id,kind,status,snapshot,params,retry_of)
                                 VALUES(?,?,?,?,?,?,?,?)""",
                              (self.id, self.uid, self.instance_id, self.kind, status, json.dumps(snapshot),
                               json.dumps(self.params), self.retry_of))
                else:
                    c.execute("UPDATE launch_tasks SET status=?,snapshot=? WHERE id=?",
                              (status, json.dumps(snapshot), self.id))
                if self.kind == "sync" and status == "success":
                    # Single-folder sync invalidates the previous full-pack association.
                    pack = self.params.get("pack")
                    c.execute("UPDATE game_instances SET pack_owner=?,pack=? WHERE id=?",
                              (self.uid, json.dumps(pack) if pack else None, self.instance_id))
            self.status = status
        except sqlite3.Error as exc:
            if self.status is None:
                raise HTTPException(503, "无法创建本地任务记录") from exc
            # Reporting failures must not roll back a successful filesystem commit.
            logging.getLogger(__name__).exception("Failed to update launcher task %s", self.id)
        self.next_save = time.monotonic() + .5
