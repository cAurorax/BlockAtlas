"""Page floors and their nested replies independently, retaining direct reply targets."""

from fastapi import HTTPException

# Display all descendants on a single level under their floor. No migration of old
# comment chains is needed; parent_id still identifies the actual reply recipient.
DESCENDANTS = """
    WITH RECURSIVE replies(id) AS (
        SELECT id FROM visible_comments WHERE post_id=:post AND parent_id=:root
        UNION ALL
        SELECT c.id FROM visible_comments c JOIN replies r ON c.parent_id=r.id WHERE c.post_id=:post
    )
    SELECT id FROM replies
"""
FLOORS = "SELECT id FROM visible_comments WHERE post_id=:post AND parent_id IS NULL"

# Only look up authors, recipients and reactions for the rows being returned.
DETAILS = """
    SELECT c.*, u.nickname, recipient.nickname AS reply_to,
           (SELECT count(*) FROM comment_likes WHERE comment_id=c.id) AS likes,
           EXISTS(SELECT 1 FROM comment_likes WHERE comment_id=c.id AND user_id=:uid) AS liked
    FROM visible_comments c JOIN users u ON u.id=c.user_id
    LEFT JOIN visible_comments target ON target.id=c.parent_id
    LEFT JOIN users recipient ON recipient.id=target.user_id
"""


def describe(con, comment_id, uid):
    return dict(con.execute(
        DETAILS + " WHERE c.id=:id", {"id": comment_id, "uid": uid}
    ).fetchone())


def totals(con, post_id):
    return dict(con.execute(
        """SELECT count(*) AS total, count(*)-count(parent_id) AS floors
           FROM visible_comments WHERE post_id=?""", (post_id,)
    ).fetchone())


def _page(con, post_id, uid, root, before, limit):
    params = {"post": post_id, "uid": uid, "root": root, "before": before, "limit": limit}
    if root:
        source = DESCENDANTS + (" WHERE id<:before" if before else "")
    else:
        source = FLOORS + (" AND id<:before" if before else "")
    left = con.execute(f"SELECT count(*) FROM ({source})", params).fetchone()[0]
    rows = con.execute(
        DETAILS + f" WHERE c.id IN ({source} ORDER BY id DESC LIMIT :limit) ORDER BY c.id DESC",
        params,
    )
    items = [dict(row) for row in rows]
    if not root:
        for index, floor in enumerate(items):
            floor["floor"] = left - index
            floor["replies"] = _page(con, post_id, uid, floor["id"], None, 2)
    return {"items": items, "remaining": left - len(items)}


def page(con, post_id, uid, root, before, limit):
    if root and not con.execute(
        "SELECT 1 FROM visible_comments WHERE id=? AND post_id=? AND parent_id IS NULL",
        (root, post_id),
    ).fetchone():
        raise HTTPException(404, "该楼层不存在")
    return {**totals(con, post_id), **_page(con, post_id, uid, root, before, limit)}
