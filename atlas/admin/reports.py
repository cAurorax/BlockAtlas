"""Post and comment reports share a queue and a transactional human decision."""

import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth.security import revision_time
from backend.core.policy import audit
from backend.database.migrations import schema


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=250)


class Decision(BaseModel):
    action: Literal["keep", "hide"]
    note: str = Field(min_length=1, max_length=300)
    observed: str = Field(min_length=1, max_length=80)


def pending_comments(c, uid, ids):
    return {
        row[0]
        for row in c.execute(
            """SELECT comment_id FROM reports WHERE uid=? AND done=0
               AND comment_id IN (SELECT value FROM json_each(?))""",
            (uid, json.dumps(ids)),
        )
    }


def evidence(c, rid):
    report = c.execute(
        """SELECT r.*, p.content,p.hidden,p.updated_at,cm.hidden AS comment_hidden
           FROM reports r JOIN posts p ON p.id=r.pid
           LEFT JOIN comments cm ON cm.id=r.comment_id AND cm.post_id=r.pid WHERE r.id=?""",
        (rid,),
    ).fetchone()
    if not report:
        raise HTTPException(404, "举报不存在")
    return dict(report)


def submit(c, pid, uid, reason, comment_id=None):
    reason = reason.strip()
    if not reason:
        raise HTTPException(422, "请填写举报理由")
    # Only a closed ticket can be reopened. Repeated clicks must not overwrite evidence.
    saved = c.execute(
        """INSERT INTO reports(pid,uid,reason,stamp,comment_id) VALUES(?,?,?,?,?)
           ON CONFLICT DO UPDATE SET reason=excluded.reason,stamp=excluded.stamp,done=0
           WHERE reports.done=1""",
        (pid, uid, reason, revision_time(), comment_id),
    )
    return {"ok": True, "duplicate": not saved.rowcount}


def install(app, db, current, admin, get_post):
    with db.connect() as c:
        schema(
            c,
            "reports",
            1,
            """
    CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,pid INTEGER REFERENCES posts(id) ON DELETE CASCADE,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,reason TEXT,stamp TEXT,done INTEGER DEFAULT 0,UNIQUE(pid,uid));
        """,
        )

        # v1 had UNIQUE(pid,uid), which prevented separate reports on the same thread.
        schema(
            c,
            "reports",
            2,
            """
            CREATE TABLE reports_v2(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pid INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                reason TEXT NOT NULL, stamp TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
                comment_id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
                UNIQUE(comment_id,uid)
            );
            INSERT INTO reports_v2(id,pid,uid,reason,stamp,done)
                SELECT id,pid,uid,reason,stamp,done FROM reports;
            DROP TABLE reports;
            ALTER TABLE reports_v2 RENAME TO reports;
            CREATE UNIQUE INDEX post_reporter ON reports(pid,uid) WHERE comment_id IS NULL;
            CREATE INDEX report_queue ON reports(done,stamp DESC);
        """,
        )

    @app.post("/api/posts/{pid}/report")
    def report(pid: int, b: Reason, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            post = get_post(c, pid, u)
            if post["user_id"] == u["id"]:
                raise HTTPException(403, "不能举报自己的帖子")
            return submit(c, pid, u["id"], b.reason)

    @app.post("/api/comments/{comment_id}/report")
    def report_comment(comment_id: int, b: Reason, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            comment = c.execute(
                "SELECT post_id,user_id FROM visible_comments WHERE id=?", (comment_id,)
            ).fetchone()
            if not comment:
                raise HTTPException(404, "评论不存在")
            post = get_post(c, comment["post_id"], u)
            if post["hidden"]:
                raise HTTPException(403, "已下架动态不能举报评论")
            if comment["user_id"] == u["id"]:
                raise HTTPException(403, "不能举报自己的评论")
            return submit(c, comment["post_id"], u["id"], b.reason, comment_id)

    @app.get("/api/admin/reports")
    def reports(u=Depends(admin)):
        with db.connect() as c:
            return [
                dict(r)
                for r in c.execute(
                    """SELECT r.*,u.nickname,p.content,p.hidden,cm.content AS comment_content,
                              author.nickname AS comment_author,cm.hidden AS comment_hidden
                       FROM reports r JOIN users u ON u.id=r.uid JOIN posts p ON p.id=r.pid
                       LEFT JOIN comments cm ON cm.id=r.comment_id AND cm.post_id=r.pid
                       LEFT JOIN users author ON author.id=cm.user_id
                       ORDER BY r.done,r.stamp DESC LIMIT 150"""
                )
            ]

    @app.post("/api/admin/reports/{rid}/close")
    def close(rid: int, u=Depends(admin)):
        with db.connect() as c:
            if not c.execute("UPDATE reports SET done=1 WHERE id=?", (rid,)).rowcount:
                raise HTTPException(404, "举报不存在")
            audit(c, u, "处理举报", rid)
            return {"ok": True}


def install_decisions(app, db, admin):
    @app.post("/api/admin/reports/{rid}/decision")
    def decide(rid: int, b: Decision, u=Depends(admin)):
        note = b.note.strip()
        if not note:
            raise HTTPException(422, "请记录处理原因")
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            r = evidence(c, rid)
            if r["done"] or b.observed != r["stamp"] + "|" + r["updated_at"]:
                raise HTTPException(409, "原帖或举报已更新，请刷新后重新核实")
            cid = r["comment_id"]
            target = f"举报 #{rid} · 帖子 #{r['pid']}"
            if cid is not None:
                target += f" · 评论 #{cid}"
                if r["comment_hidden"] != 0:
                    raise HTTPException(409, "评论已下架或不存在，请刷新工单")
            if b.action == "hide":
                if cid is None:
                    c.execute("UPDATE posts SET hidden=1 WHERE id=?", (r["pid"],))
                else:
                    # Keep other players' replies visible, without exposing the removed text.
                    c.execute(
                        """UPDATE comments SET parent_id=(SELECT parent_id FROM comments WHERE id=?)
                           WHERE parent_id=? AND post_id=?""",
                        (cid, cid, r["pid"]),
                    )
                    c.execute("UPDATE comments SET hidden=1 WHERE id=?", (cid,))
                    c.execute("UPDATE reports SET done=1 WHERE comment_id=?", (cid,))
            c.execute("UPDATE reports SET done=1 WHERE id=?", (rid,))
            result = "下架" if b.action == "hide" else "不改变可见性"
            audit(c, u, "review_decision", f"{target} · {result}：{note}")
        return {"ok": True}
