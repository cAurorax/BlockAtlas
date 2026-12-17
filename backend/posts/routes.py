"""Plaza endpoints. FeedOrders belongs to one app, independently of other factories."""

from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query

from backend.core.contracts import CommunityFeatures
from backend.core.models import PostInput, RatingInput
from backend.core.policy import audit, get_post
from backend.database.connection import Database, literal_pattern

from .feed import FeedOrders, FeedQuery, feed_bounds, serialize_posts
from .service import save_post, serialize


def register_post_routes(
    app: FastAPI, db: Database, current_user, features: CommunityFeatures, remove_files
) -> None:
    user_dependency = Depends(current_user)
    orders = FeedOrders()

    def view_count(con, pid):
        return con.execute("SELECT count(*) FROM post_views WHERE post_id=?", (pid,)).fetchone()[0]

    @app.post("/api/posts/{post_id}/view")
    def record_view(post_id: int, user=user_dependency):
        with db.connect() as con:
            post = get_post(con, post_id, user)
            if post["user_id"] != user["id"] and not post["hidden"]:
                con.execute("INSERT OR IGNORE INTO post_views VALUES (?,?)", (post_id, user["id"]))
            return {"views": view_count(con, post_id)}

    @app.get("/api/posts")
    def list_posts(
        q: str = "",
        tag: Annotated[list[str] | None, Query(max_length=5)] = None,
        start: date | None = None,
        end: date | None = None,
        scope: str = Query("all", pattern="^(all|mine|friends)$"),
        category: str = Query("all", pattern="^(all|image|video|pack|top|recommended)$"),
        stream: bool = False,
        snapshot: str | None = Query(None, max_length=32),
        offset: int = Query(0, ge=0),
        author_id: int | None = Query(None, ge=1),
        page: int = Query(1, ge=1),
        page_size: int = Query(12, ge=1, le=50),
        user=user_dependency,
    ):
        if start and end and start > end:
            raise HTTPException(422, "开始日期不能晚于结束日期")
        clauses, params = ["1=1"], []
        if q:
            clauses.append("(p.title LIKE ? ESCAPE '!' OR p.content LIKE ? ESCAPE '!')")
            params.extend([literal_pattern(q)] * 2)
        order = "p.created_at DESC,p.id DESC"
        if category in ("image", "video"):
            clauses.append("EXISTS(SELECT 1 FROM media m WHERE m.post_id=p.id AND m.kind=?)")
            params.append(category)
        elif category == "pack":
            clauses.append(features.pack_predicate)
        elif category == "top":
            order = "(SELECT avg(r.score) FROM ratings r WHERE r.post_id=p.id) DESC," + order
        for name in dict.fromkeys(filter(None, tag or [])):
            clauses.append("EXISTS(SELECT 1 FROM tags t WHERE t.post_id=p.id AND t.name=?)")
            params.append(name)
        first, stop = feed_bounds(start, end)
        if first:
            clauses.append("p.created_at >= ?")
            params.append(first)
        if stop:
            clauses.append("p.created_at < ?")
            params.append(stop)
        if author_id is not None:
            clauses.append("p.user_id=?")
            params.append(author_id)
        if scope == "mine":
            clauses.append("p.user_id=?")
            params.append(user["id"])
        with db.connect() as con:
            con.execute("BEGIN")
            query = FeedQuery(
                con, user, scope, " AND ".join(clauses), params, order, category == "recommended"
            )
            if stream:
                batch, extra = orders.page(user["id"], snapshot, offset, page_size, query.ids, query.fetch)
            else:
                batch, extra = query.page(page, page_size)
            return {
                **extra,
                "items": serialize_posts(con, batch, user, features.read_attachments),
                "page": page,
                "page_size": page_size,
            }

    @app.get("/api/posts/{post_id}")
    def post_detail(post_id: int, user=user_dependency):
        with db.connect() as con:
            return serialize(con, get_post(con, post_id, user), user, features)

    @app.post("/api/posts", status_code=201)
    def create_post(body: PostInput, user=user_dependency):
        with db.connect() as con:
            return save_post(con, body, user, features)

    @app.put("/api/posts/{post_id}")
    def update_post(post_id: int, body: PostInput, user=user_dependency):
        with db.connect() as con:
            return save_post(con, body, user, features, post_id)

    @app.delete("/api/posts/{post_id}")
    def delete_post(post_id: int, user=user_dependency):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            get_post(con, post_id, user, owner=user["role"] != "admin")
            files = [r[0] for r in con.execute("SELECT filename FROM media WHERE post_id=?", (post_id,))]
            con.execute("DELETE FROM posts WHERE id=?", (post_id,))
            audit(con, user, "delete_post", post_id)
        remove_files(files)
        return {"ok": True}

    @app.put("/api/posts/{post_id}/rating")
    def rate(post_id: int, body: RatingInput, user=user_dependency):
        with db.connect() as con:
            post = get_post(con, post_id, user)
            if post["user_id"] == user["id"] or post["hidden"]:
                raise HTTPException(403, "不能评价自己或已下架的动态")
            con.execute(
                "INSERT INTO ratings VALUES(?,?,?) ON CONFLICT(post_id,user_id) DO UPDATE SET score=excluded.score",
                (post_id, user["id"], body.score),
            )
            return serialize(con, post, user, features)
