"""Post mutations and serialization share the caller's database transaction."""

from fastapi import HTTPException

from backend.auth.security import now, revision_time
from backend.core.contracts import CommunityFeatures
from backend.core.models import PostInput
from backend.core.policy import get_post, mask_words, sensitive_words

from .feed import serialize_posts


def serialize(con, post, user, features: CommunityFeatures):
    return serialize_posts(con, [post], user, features.read_attachments)[0]


def save_post(con, body: PostInput, user, features: CommunityFeatures, post_id=None):
    if not body.title.strip() and not body.content.strip() and not body.media_ids:
        raise HTTPException(422, "标题、正文和媒体至少填写一项")
    if len(set(body.media_ids)) != len(body.media_ids):
        raise HTTPException(422, "不能重复添加同一媒体")
    # Reserve a writer before checking media. Another request must not be able
    # to claim the same upload between validation and attachment.
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    if post_id is not None:
        get_post(con, post_id, user, owner=True)
    if body.media_ids:
        marks = ",".join("?" for _ in body.media_ids)
        available = con.execute(
            f"SELECT count(*) FROM media WHERE id IN ({marks}) "
            "AND user_id=? AND (post_id IS NULL OR post_id=?)",
            (*body.media_ids, user["id"], post_id),
        ).fetchone()[0]
        if available != len(body.media_ids):
            raise HTTPException(403, "媒体不存在、不属于本人或已被其他动态使用")
    words = sensitive_words(con)
    title = mask_words(body.title.strip(), words)
    content = mask_words(body.content.strip(), words)
    if post_id is None:
        post_id = con.execute(
            "INSERT INTO posts(user_id,title,content,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (user["id"], title, content, body.visibility, now(), now()),
        ).lastrowid
    else:
        con.execute(
            "UPDATE posts SET title=coalesce(?,title),content=?,visibility=?,updated_at=? WHERE id=?",
            (
                title if "title" in body.model_fields_set else None,
                content,
                body.visibility,
                revision_time(),
                post_id,
            ),
        )
        con.execute("DELETE FROM tags WHERE post_id=?", (post_id,))
        con.execute("UPDATE media SET post_id=NULL WHERE post_id=?", (post_id,))
    con.executemany(
        "INSERT INTO tags VALUES(?,?)",
        [(post_id, tag) for tag in dict.fromkeys(mask_words(t, words) for t in body.tags)],
    )
    con.executemany(
        "UPDATE media SET post_id=? WHERE id=?",
        [(post_id, mid) for mid in body.media_ids],
    )
    if features.save_attachment:
        features.save_attachment(con, post_id, body)
    return serialize(con, get_post(con, post_id, user), user, features)
