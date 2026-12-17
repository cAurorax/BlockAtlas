"""Administrator-only moderation, audit and community statistics."""

from datetime import UTC, datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query

from backend.core.models import ToggleInput, WordInput, public_user
from backend.database.connection import Database, literal_pattern


def register_admin_routes(app: FastAPI, db: Database, admin, get_post, audit, remove_files) -> None:
    admin_dependency = Depends(admin)

    @app.get("/api/admin/users")
    def admin_users(q: str = "", page: int = Query(1, ge=1), user=admin_dependency):
        pattern = literal_pattern(q)
        with db.connect() as con:
            con.execute("BEGIN")
            match = " FROM users WHERE username LIKE ? ESCAPE '!' OR nickname LIKE ? ESCAPE '!'"
            params = (pattern, pattern)
            total = con.execute("SELECT count(*)" + match, params).fetchone()[0]
            offset = (page - 1) * 20
            rows = (
                con.execute("SELECT *" + match + " ORDER BY id LIMIT 20 OFFSET ?", (*params, offset))
                if offset < total
                else ()
            )
            return {"items": [public_user(row) for row in rows], "total": total, "page": page}

    @app.put("/api/admin/users/{uid}/status")
    def toggle_user(uid: int, body: ToggleInput, user=admin_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            target = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not target:
                raise HTTPException(404, "用户不存在")
            if target["role"] == "admin":
                raise HTTPException(403, "管理员账号不可停用")
            con.execute("UPDATE users SET disabled=? WHERE id=?", (int(not body.enabled), uid))
            if not body.enabled:
                con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            audit(con, user, "enable_user" if body.enabled else "disable_user", uid)
            return {"ok": True}

    @app.delete("/api/admin/users/{uid}")
    def delete_user(uid: int, user=admin_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            target = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not target:
                raise HTTPException(404, "用户不存在")
            if target["role"] == "admin":
                raise HTTPException(403, "不可删除管理员")
            files = [r[0] for r in con.execute("SELECT filename FROM media WHERE user_id=?", (uid,))]
            con.execute("DELETE FROM users WHERE id=?", (uid,))
            audit(con, user, "delete_user", uid)
        remove_files(files)
        return {"ok": True}

    @app.put("/api/admin/posts/{post_id}/status")
    def toggle_post(post_id: int, body: ToggleInput, user=admin_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            get_post(con, post_id, user)
            con.execute("UPDATE posts SET hidden=? WHERE id=?", (int(not body.enabled), post_id))
            audit(con, user, "restore_post" if body.enabled else "hide_post", post_id)
            return {"ok": True}

    @app.get("/api/admin/words")
    def words(user=admin_dependency):
        with db.connect() as con:
            return [r[0] for r in con.execute("SELECT word FROM sensitive_words ORDER BY word")]

    @app.post("/api/admin/words", status_code=201)
    def add_word(body: WordInput, user=admin_dependency):
        word = body.word.strip()
        if not word:
            raise HTTPException(422, "敏感词不能为空")
        with db.connect() as con:
            con.execute("INSERT OR IGNORE INTO sensitive_words VALUES(?)", (word,))
            audit(con, user, "add_word", word)
        return {"ok": True}

    @app.delete("/api/admin/words")
    def delete_word(word: str, user=admin_dependency):
        with db.connect() as con:
            con.execute("DELETE FROM sensitive_words WHERE word=?", (word,))
            audit(con, user, "delete_word", word)
        return {"ok": True}

    @app.get("/api/admin/audit")
    def logs(user=admin_dependency):
        with db.connect() as con:
            return [
                dict(r)
                for r in con.execute(
                    "SELECT a.*,coalesce(u.nickname,'已删除用户') AS actor FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 100"
                )
            ]

    @app.get("/api/admin/stats")
    def stats(user=admin_dependency):
        with db.connect() as con:
            counts = {
                t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("users", "posts", "ratings")
            }
            counts["comments"] = con.execute("SELECT count(*) FROM visible_comments").fetchone()[0]
            counts["active_7d"] = con.execute(
                "SELECT count(*) FROM users WHERE last_active>=? AND role='user'",
                ((datetime.now(UTC) - timedelta(days=7)).isoformat(),),
            ).fetchone()[0]
            counts["hidden"] = con.execute("SELECT count(*) FROM posts WHERE hidden=1").fetchone()[0]
            today = datetime.now(timezone(timedelta(hours=8))).date()
            trend = []
            for offset in range(6, -1, -1):
                day = str(today - timedelta(days=offset))
                trend.append(
                    {
                        "date": day,
                        "posts": con.execute(
                            "SELECT count(*) FROM posts WHERE date(created_at,'+8 hours')=?",
                            (day,),
                        ).fetchone()[0],
                        "users": con.execute(
                            "SELECT count(*) FROM users WHERE date(created_at,'+8 hours')=?",
                            (day,),
                        ).fetchone()[0],
                    }
                )
            kinds = [
                dict(r)
                for r in con.execute(
                    "SELECT CASE WHEN EXISTS(SELECT 1 FROM media m WHERE m.post_id=p.id AND kind='video') THEN 'video' WHEN EXISTS(SELECT 1 FROM media m WHERE m.post_id=p.id) THEN 'image' ELSE 'text' END AS kind,count(*) AS count FROM posts p GROUP BY kind"
                )
            ]
            tags = [
                dict(r)
                for r in con.execute(
                    "SELECT name,count(*) AS count FROM tags GROUP BY name ORDER BY count DESC,name LIMIT 8"
                )
            ]
            top_users = [
                dict(r)
                for r in con.execute(
                    """SELECT u.id,u.nickname,u.username,
                              (SELECT count(*) FROM posts p WHERE p.user_id=u.id) AS posts,
                              (SELECT count(*) FROM visible_comments c WHERE c.user_id=u.id) AS comments,
                              (SELECT count(*) FROM ratings r WHERE r.user_id=u.id) AS ratings,
                              ((SELECT count(*) FROM posts p WHERE p.user_id=u.id)
                               + (SELECT count(*) FROM visible_comments c WHERE c.user_id=u.id)
                               + (SELECT count(*) FROM ratings r WHERE r.user_id=u.id)) AS total
                       FROM users u
                       WHERE u.role='user'
                       ORDER BY ((SELECT count(*) FROM posts p WHERE p.user_id=u.id)*3
                                 + (SELECT count(*) FROM visible_comments c WHERE c.user_id=u.id)*2
                                 + (SELECT count(*) FROM ratings r WHERE r.user_id=u.id)) DESC, u.id ASC
                       LIMIT 6"""
                )
            ]
            return {"counts": counts, "trend": trend, "kinds": kinds, "tags": tags, "top_users": top_users}
