"""Post comments, threaded replies and likes."""

from fastapi import Depends, FastAPI, HTTPException, Query

from backend.auth.security import now
from backend.core.contracts import CommunityFeatures
from backend.core.models import CommentInput, ToggleInput
from backend.database.connection import Database

from . import discussion


def register_discussion_routes(
    app: FastAPI, db: Database, current_user, get_post, filter_text, features: CommunityFeatures
) -> None:
    user_dependency = Depends(current_user)

    def mark_pending(con, uid, items):
        if not items or not features.pending_comment_reports:
            return
        rows = items + [reply for item in items for reply in item.get("replies", {}).get("items", [])]
        pending = features.pending_comment_reports(con, uid, tuple(row["id"] for row in rows))
        for row in rows:
            row["my_report_pending"] = row["id"] in pending

    @app.get("/api/posts/{post_id}/comments")
    def comments(post_id: int, user=user_dependency):
        with db.connect() as con:
            con.execute("BEGIN")
            get_post(con, post_id, user)
            items = [
                dict(r)
                for r in con.execute(
                    "SELECT c.*,u.nickname FROM visible_comments c JOIN users u ON c.user_id=u.id WHERE post_id=? ORDER BY c.id",
                    (post_id,),
                )
            ]
            mark_pending(con, user["id"], items)
            return items

    @app.get("/api/posts/{post_id}/discussion")
    def list_discussion(
        post_id: int,
        root: int | None = Query(None, ge=1),
        before: int | None = Query(None, ge=1),
        limit: int = Query(5, ge=1, le=20),
        user=user_dependency,
    ):
        with db.connect() as con:
            con.execute("BEGIN")
            get_post(con, post_id, user)
            data = discussion.page(con, post_id, user["id"], root, before, limit)
            mark_pending(con, user["id"], data["items"])
            return data

    @app.put("/api/comments/{comment_id}/like")
    def like_comment(comment_id: int, body: ToggleInput, user=user_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT post_id FROM visible_comments WHERE id=?", (comment_id,)).fetchone()
            if not row:
                raise HTTPException(404, "评论不存在")
            post = get_post(con, row["post_id"], user)
            if post["hidden"]:
                raise HTTPException(403, "已下架动态不能点赞")
            if body.enabled:
                con.execute("INSERT OR IGNORE INTO comment_likes VALUES(?,?)", (comment_id, user["id"]))
            else:
                con.execute("DELETE FROM comment_likes WHERE comment_id=? AND user_id=?", (comment_id, user["id"]))
            count = con.execute("SELECT count(*) FROM comment_likes WHERE comment_id=?", (comment_id,)).fetchone()[0]
            return {"likes": count, "liked": body.enabled}

    @app.post("/api/posts/{post_id}/comments", status_code=201)
    def add_comment(post_id: int, body: CommentInput, user=user_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            post = get_post(con, post_id, user)
            if post["hidden"]:
                raise HTTPException(403, "已下架动态不能评论")
            if not body.content.strip():
                raise HTTPException(422, "评论不能为空")
            if (
                body.parent_id is not None
                and not con.execute(
                    "SELECT 1 FROM visible_comments WHERE id=? AND post_id=?",
                    (body.parent_id, post_id),
                ).fetchone()
            ):
                raise HTTPException(422, "回复目标不属于此动态")
            cid = con.execute(
                "INSERT INTO comments(post_id,user_id,content,parent_id,created_at) VALUES(?,?,?,?,?)",
                (
                    post_id,
                    user["id"],
                    filter_text(con, body.content.strip()),
                    body.parent_id,
                    now(),
                ),
            ).lastrowid
            return {"id": cid, "comment": discussion.describe(con, cid, user["id"]),
                    **discussion.totals(con, post_id)}

    @app.delete("/api/comments/{comment_id}")
    def delete_comment(comment_id: int, user=user_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM visible_comments WHERE id=?", (comment_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "评论不存在")
            post = get_post(con, row["post_id"], user)
            if user["role"] != "admin" and user["id"] not in (
                row["user_id"],
                post["user_id"],
            ):
                raise HTTPException(403, "不能删除此评论")
            con.execute("DELETE FROM comments WHERE id=?", (comment_id,))
            return {"ok": True, **discussion.totals(con, row["post_id"])}
