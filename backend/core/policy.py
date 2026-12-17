"""Shared community policies. Call with the transaction that owns the operation."""

from fastapi import HTTPException

from backend.auth.security import can_view_post, now


def audit(con, user, action, target):
    con.execute(
        "INSERT INTO audit_logs(actor_id,action,target,created_at) VALUES(?,?,?,?)",
        (user["id"], action, str(target), now()),
    )


def sensitive_words(con):
    return tuple(
        word for (word,) in con.execute("SELECT word FROM sensitive_words ORDER BY length(word) DESC") if word
    )


def mask_words(text, words):
    for word in words:
        text = text.replace(word, "*" * len(word))
    return text


def filter_text(con, text):
    return mask_words(text, sensitive_words(con))


def friends(con, a, b):
    return (
        con.execute(
            "SELECT 1 FROM friends WHERE status='accepted' AND ((requester=? AND receiver=?) OR (requester=? AND receiver=?))",
            (a, b, b, a),
        ).fetchone()
        is not None
    )


def visible(con, post, user):
    needs_friend = (
        post["visibility"] == "friends"
        and not post["hidden"]
        and user["role"] != "admin"
        and post["user_id"] != user["id"]
    )
    return can_view_post(post, user, needs_friend and friends(con, post["user_id"], user["id"]))


def get_post(con, post_id, user, owner=False):
    post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
    if not post or not visible(con, post, user):
        raise HTTPException(404, "动态不存在或无权查看")
    if owner and post["user_id"] != user["id"]:
        raise HTTPException(403, "只能修改自己的动态")
    return post
