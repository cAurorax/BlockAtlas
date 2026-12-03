"""Per-account draft selection, with the original draft kept as profile 0."""

import json
from typing import Annotated

from fastapi import Depends, HTTPException, Path
from pydantic import BaseModel, Field, field_validator


DEFAULT_NAME = "默认草稿"
MAX_ID = 2**63 - 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS pack_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    data TEXT NOT NULL,
    UNIQUE(uid, name), UNIQUE(uid, id)
);
CREATE TABLE IF NOT EXISTS pack_profile_selection (
    uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    profile_id INTEGER NOT NULL,
    FOREIGN KEY (uid, profile_id) REFERENCES pack_profiles(uid, id) ON DELETE CASCADE
);
"""


class NewProfile(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    copy_current: bool = False
    source_id: int | None = Field(default=None, ge=0, le=MAX_ID)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


def initial_draft():
    return dict(mods=["fabric-api", "sodium"], locks=[], history=[], last="初始轻量生存包", messages=[])


def active_id(con, uid):
    row = con.execute("SELECT profile_id FROM pack_profile_selection WHERE uid=?", (uid,)).fetchone()
    return row[0] if row else 0


def load(con, uid):
    row = con.execute(
        """SELECT coalesce(s.profile_id, 0) AS profile_id, coalesce(p.data, d.data) AS data
           FROM (SELECT ? AS uid) u
           LEFT JOIN pack_profile_selection s ON s.uid=u.uid
           LEFT JOIN pack_profiles p ON p.id=s.profile_id AND p.uid=u.uid
           LEFT JOIN drafts d ON d.uid=u.uid""", (uid,)
    ).fetchone()
    state = json.loads(row["data"]) if row["data"] else initial_draft()
    return {**state, "profile_id": row["profile_id"]}


def require_current(state, expected_id):
    if expected_id is not None and expected_id != state["profile_id"]:
        raise HTTPException(409, "当前草稿已切换，请刷新后重试")


def save(con, uid, state):
    profile_id = state["profile_id"]
    raw = json.dumps({key: value for key, value in state.items() if key != "profile_id"})
    if profile_id:
        result = con.execute(
            """UPDATE pack_profiles SET data=? WHERE uid=? AND id=? AND EXISTS
               (SELECT 1 FROM pack_profile_selection WHERE uid=? AND profile_id=?)""",
            (raw, uid, profile_id, uid, profile_id),
        )
    else:
        result = con.execute(
            """INSERT INTO drafts (uid, data) SELECT ?, ?
               WHERE NOT EXISTS (SELECT 1 FROM pack_profile_selection WHERE uid=?)
               ON CONFLICT(uid) DO UPDATE SET data=excluded.data""", (uid, raw, uid)
        )
    if result.rowcount != 1:
        raise HTTPException(409, "当前草稿已切换，请刷新后重试")


def profile_name(con, uid, profile_id):
    if not profile_id:
        return DEFAULT_NAME
    row = con.execute("SELECT name FROM pack_profiles WHERE uid=? AND id=?", (uid, profile_id)).fetchone()
    if not row:
        raise HTTPException(404, "草稿不存在")
    return row["name"]


def select(con, uid, profile_id):
    if profile_id:
        con.execute(
            """INSERT INTO pack_profile_selection VALUES (?, ?)
               ON CONFLICT(uid) DO UPDATE SET profile_id=excluded.profile_id""", (uid, profile_id)
        )
    else:
        con.execute("DELETE FROM pack_profile_selection WHERE uid=?", (uid,))


def install(app, db, current):
    with db.connect() as con:
        con.executescript(SCHEMA)

    @app.get("/api/pack/drafts")
    def list_profiles(user=Depends(current)):
        uid = user["id"]
        with db.connect() as con:
            con.execute("BEGIN")
            items = [{"id": 0, "name": DEFAULT_NAME}]
            items.extend(dict(row) for row in con.execute("SELECT id,name FROM pack_profiles WHERE uid=? ORDER BY id", (uid,)))
            return {"active_id": active_id(con, uid), "items": items}

    @app.post("/api/pack/drafts", status_code=201)
    def create_profile(body: NewProfile, user=Depends(current)):
        uid = user["id"]
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if body.name == DEFAULT_NAME or con.execute("SELECT 1 FROM pack_profiles WHERE uid=? AND name=?", (uid, body.name)).fetchone():
                raise HTTPException(409, "已有同名草稿")
            state = initial_draft()
            if body.copy_current:
                source = load(con, uid)
                require_current(source, body.source_id)
                state.update({key: source[key] for key in ("mods", "locks", "origin", "pins") if key in source})
                state["last"] = "已复制草稿"
            profile_id = con.execute(
                "INSERT INTO pack_profiles(uid,name,data) VALUES(?,?,?)", (uid, body.name, json.dumps(state))
            ).lastrowid
            select(con, uid, profile_id)
            return {"id": profile_id, "name": body.name}

    @app.post("/api/pack/drafts/{profile_id}/activate")
    def activate(profile_id: Annotated[int, Path(ge=0, le=MAX_ID)], user=Depends(current)):
        uid = user["id"]
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            name = profile_name(con, uid, profile_id)
            select(con, uid, profile_id)
            return {"id": profile_id, "name": name}
