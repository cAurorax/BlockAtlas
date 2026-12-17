"""Resource bookmarks, version-specific player field tests, and post reports."""

import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from atlas.admin import reports
from atlas.admin.reports import Reason as Reason
from atlas.resources.mod_projects import project_card
from backend.auth.security import now
from backend.core.policy import filter_text
from backend.database.migrations import schema


class Evidence(BaseModel):
    result: Literal["成功", "异常", "未启动"]
    note: str = Field(min_length=1, max_length=400)
    version: str = Field(min_length=1, max_length=100)


def install(app, db, current, admin, get_post):
    with db.connect() as c:
        schema(
            c,
            "resource_feedback",
            1,
            """
    CREATE TABLE IF NOT EXISTS saved(uid INTEGER REFERENCES users(id) ON DELETE CASCADE,slug TEXT REFERENCES resources(slug),version TEXT NOT NULL,PRIMARY KEY(uid,slug));
    CREATE TABLE IF NOT EXISTS saved_projects(
        uid INTEGER REFERENCES users(id) ON DELETE CASCADE, slug TEXT NOT NULL, data TEXT NOT NULL,
        PRIMARY KEY(uid,slug));
    CREATE TABLE IF NOT EXISTS fieldtests(uid INTEGER REFERENCES users(id) ON DELETE CASCADE,slug TEXT REFERENCES resources(slug),version TEXT,result TEXT,note TEXT,stamp TEXT,PRIMARY KEY(uid,slug,version));
    """,
        )

    def resource(c, k):
        r = c.execute("SELECT data FROM resources WHERE slug=?", (k,)).fetchone()
        if not r:
            raise HTTPException(404, "资源不存在")
        return json.loads(r[0])

    @app.get("/api/library/{slug}/notes")
    def notes(slug: str, u=Depends(current)):
        with db.connect() as c:
            v = resource(c, slug)
            star = c.execute(
                "SELECT version FROM saved WHERE uid=? AND slug=? UNION ALL "
                "SELECT NULL FROM saved_projects WHERE uid=? AND slug=?",
                (u["id"], slug, u["id"], slug),
            ).fetchone()
            rows = c.execute(
                "SELECT nickname,version,result,note,stamp FROM fieldtests JOIN users ON users.id=uid WHERE slug=? ORDER BY stamp DESC LIMIT 100",
                (slug,),
            )
            return {
                "saved": bool(star),
                "changed": bool(star and star[0] != v["id"]),
                "notes": [dict(x) for x in rows],
            }

    @app.put("/api/library/{slug}/bookmark")
    def bookmark(slug: str, u=Depends(current)):
        # A project can be followed even if no compatible release exists. Keep
        # such cards out of resources, which is also the installable catalog.
        key = (u["id"], slug)
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute(
                "DELETE FROM saved_projects WHERE uid=? AND slug=?", key
            ).rowcount:
                return {"saved": False}
            if c.execute("DELETE FROM saved WHERE uid=? AND slug=?", key).rowcount:
                return {"saved": False}
            row = c.execute(
                "SELECT data FROM resources WHERE slug=?", (slug,)
            ).fetchone()
            if row:
                c.execute(
                    "INSERT INTO saved VALUES(?,?,?)", (*key, json.loads(row[0])["id"])
                )
                return {"saved": True}
        provider = app.state.catalog_service.provider
        card = project_card(provider.project_info(slug), slug)
        card.update(provider.known_availability(slug))
        with db.connect() as c:
            c.execute(
                "INSERT OR IGNORE INTO saved_projects SELECT ?,?,? "
                "WHERE NOT EXISTS(SELECT 1 FROM saved WHERE uid=? AND slug=?)",
                (*key, json.dumps(card, ensure_ascii=False), *key),
            )
        return {"saved": True}

    @app.get("/api/bookmarks")
    def bookmarks(details: bool = False, u=Depends(current)):
        uid = u["id"]
        with db.connect() as c:
            if not details:
                return [
                    row[0]
                    for row in c.execute(
                        "SELECT slug FROM saved WHERE uid=? UNION SELECT slug FROM saved_projects WHERE uid=?",
                        (uid, uid),
                    )
                ]
            rows = c.execute(
                """
                SELECT COALESCE(resources.data, favorites.data) FROM (
                    SELECT slug, NULL AS data FROM saved WHERE uid=?
                    UNION ALL SELECT slug, data FROM saved_projects WHERE uid=?
                ) AS favorites LEFT JOIN resources USING(slug)
            """,
                (uid, uid),
            )
            cards = [json.loads(row[0]) for row in rows if row[0]]
        for card in cards:
            if card.get("project_only"):
                card.update(
                    app.state.catalog_service.provider.known_availability(card["slug"])
                )
        return cards

    @app.post("/api/library/{slug}/notes")
    def submit(slug: str, b: Evidence, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            v = resource(c, slug)
            if b.version != v["version"]:
                raise HTTPException(409, "资源版本已变，请刷新后提交")
            text = b.note.strip()
            if not text:
                raise HTTPException(422, "请填写实测条件")
            text = filter_text(c, text)
            c.execute(
                "INSERT OR REPLACE INTO fieldtests VALUES(?,?,?,?,?,?)",
                (u["id"], slug, b.version, b.result, text, now()),
            )
            return {"ok": True}

    reports.install(app, db, current, admin, get_post)
