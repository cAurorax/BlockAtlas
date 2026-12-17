"""Exercise migration, stale evidence and transactional audit failure in memory."""

import sqlite3
from contextlib import closing

from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.admin import reports
from atlas.social import feedback


def check(con):
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY);
        CREATE TABLE posts(id INTEGER PRIMARY KEY, user_id INTEGER, content TEXT, hidden INTEGER, updated_at TEXT);
        CREATE TABLE comments(id INTEGER PRIMARY KEY,post_id INTEGER,hidden INTEGER,content TEXT);
        CREATE TABLE reports(id INTEGER PRIMARY KEY, pid INTEGER, uid INTEGER, reason TEXT,
                             stamp TEXT, done INTEGER DEFAULT 0, UNIQUE(pid,uid));
        INSERT INTO users VALUES (1),(2);
        INSERT INTO posts VALUES (10,1,'original',0,'v1');
        INSERT INTO reports VALUES (7,10,2,'original reason','t1',0);
        CREATE TABLE audit_logs(actor_id INTEGER, action TEXT, target TEXT, created_at TEXT);
        CREATE TRIGGER reject_audit BEFORE INSERT ON audit_logs BEGIN SELECT RAISE(ABORT,'test'); END;
    """)

    class DB:
        @staticmethod
        def connect():
            return con

    def get_post(c, pid, user):
        return c.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()

    def actor():
        return {"id": 2}

    for _ in range(2):
        app = FastAPI()
        feedback.install(app, DB, actor, actor, get_post)
        reports.install_decisions(app, DB, actor)

    with TestClient(app, raise_server_exceptions=False) as client:
        report = "/api/posts/10/report"
        decide = "/api/admin/reports/7/decision"
        request = {"action": "hide", "note": "checked", "observed": "t1|v0"}
        assert client.post(report, json={"reason": "overwrite"}).json()["duplicate"]
        assert reports.evidence(con, 7)["reason"] == "original reason"
        assert client.post(decide, json=request).status_code == 409
        request["observed"] = "t1|v1"
        assert client.post(decide, json=request).status_code == 500
        row = reports.evidence(con, 7)
        assert row["hidden"] == row["done"] == 0
        con.execute("DROP TRIGGER reject_audit")
        assert client.post(decide, json=request).json() == {"ok": True}
        assert client.post(decide, json=request).status_code == 409
        row = reports.evidence(con, 7)
        assert row["hidden"] == row["done"] == 1
        assert (
            con.execute("SELECT count(*) FROM audit_logs WHERE action='review_decision'").fetchone()[0] == 1
        )


if __name__ == "__main__":
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as connection:
        check(connection)
