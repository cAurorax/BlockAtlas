"""Transactional store and shared invariants for the player's live pack.

Short commands acquire a write transaction before reading. Commands which do
network I/O take a snapshot and compare it under the write lock on return.
Only the caller commits: project heads, cached releases and draft changes must
all succeed or roll back together. AI conversations never enter this store.
"""
from __future__ import annotations

import json
from sqlite3 import Connection

from fastapi import HTTPException

from backend.database.migrations import schema

from .foundation import editable
from .rules import check_conflicts as check_conflicts
from .rules import complete_dependencies as complete_dependencies

SCHEMA = """
CREATE TABLE IF NOT EXISTS pack_drafts (
    uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    last TEXT NOT NULL, stamp TEXT, origin TEXT,
    history TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pack_draft_items (
    uid INTEGER NOT NULL REFERENCES pack_drafts(uid) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('mod','shader')),
    slug TEXT NOT NULL, position INTEGER NOT NULL CHECK (position >= 0),
    lock_order INTEGER CHECK (lock_order IS NULL OR (kind='mod' AND lock_order >= 0)),
    version_id TEXT, pin TEXT,
    PRIMARY KEY(uid,kind,slug),
    UNIQUE(uid,kind,position), UNIQUE(uid,lock_order)
);
CREATE INDEX IF NOT EXISTS draft_item_versions ON pack_draft_items(kind,slug,version_id);
CREATE TABLE IF NOT EXISTS pack_draft_tags (
    uid INTEGER NOT NULL REFERENCES pack_drafts(uid) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position BETWEEN 0 AND 4),
    tag TEXT NOT NULL,
    PRIMARY KEY(uid,position), UNIQUE(uid,tag)
);
"""
KINDS = (("mod", "mods", "pins"), ("shader", "shaders", "shader_pins"))


def packed_draft(draft):
    keys = ("mods", "locks", "origin", "pins", "shaders", "shader_pins", "pack_tags")
    result = {k: draft[k] for k in keys if k in draft}
    result.setdefault("shaders", [])
    result.setdefault("shader_pins", {})
    result.setdefault("pack_tags", [])
    return result


def with_diff(draft):
    source = [k for k in draft.get("origin", {}).get("mods", ["sodium"]) if k != "fabric-api"]
    return {**draft, "diff": {"added": [k for k in draft["mods"] if k not in source],
                               "removed": [k for k in source if k not in draft["mods"]]}}


def history_with(state, previous=None):
    """Always capture all selected resources, locks, tags and branch origin."""
    entry = packed_draft(state) if previous is None else previous
    return state.get("history", [])[-29:] + [entry]


def initialize(c: Connection) -> None:
    schema(c, "pack", 1, SCHEMA)


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def load_draft(c: Connection, uid: int) -> dict:
    # The three queries must observe exactly one committed version. Do not keep
    # a reader transaction open across upstream I/O, or end a caller's transaction.
    own_read = not c.in_transaction
    if own_read:
        c.execute("BEGIN")
    try:
        header = c.execute("SELECT last,stamp,origin,history FROM pack_drafts WHERE uid=?", (uid,)).fetchone()
        state = {"mods": [], "locks": [], "shaders": [], "pins": {}, "shader_pins": {},
                 "pack_tags": [], "history": [], "last": ""}
        if not header:
            state.update(mods=["sodium"], last="初始轻量生存包")
            return state
        state.update(last=header[0], history=json.loads(header[3]))
        if header[1] is not None:
            state["stamp"] = header[1]
        if header[2] is not None:
            state["origin"] = json.loads(header[2])
        locks = []
        for kind, slug, order, pin in c.execute(
            "SELECT kind,slug,lock_order,pin FROM pack_draft_items WHERE uid=? ORDER BY kind,position", (uid,)
        ):
            state["mods" if kind == "mod" else "shaders"].append(slug)
            if order is not None:
                locks.append((order, slug))
            if pin is not None:
                state["pins" if kind == "mod" else "shader_pins"][slug] = json.loads(pin)
        state["locks"] = [slug for _, slug in sorted(locks)]
        state["pack_tags"] = [tag for tag, in c.execute(
            "SELECT tag FROM pack_draft_tags WHERE uid=? ORDER BY position", (uid,))]
        return editable(state)
    finally:
        if own_read:
            c.rollback()


def begin_edit(c: Connection, uid: int, expected=None) -> None:
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    if isinstance(expected, str):
        expected = json.loads(expected)
    if expected is not None and load_draft(c, uid) != expected:
        raise HTTPException(409, "另一端刚刚修改了草稿，请刷新重试")


def _item_rows(uid, state):
    locks = {key: pos for pos, key in enumerate(state.get("locks", []))}
    if not locks.keys() <= set(state["mods"]):
        raise HTTPException(422, "不能锁定草稿以外的组件")
    for kind, collection, pins in KINDS:
        slugs = state.get(collection, [])
        if len(set(slugs)) != len(slugs):
            raise HTTPException(422, "草稿中存在重复组件")
        for position, slug in enumerate(slugs):
            pin = (state.get(pins) or {}).get(slug)
            version = (pin.get("id") or pin.get("version_id")) if pin else None
            yield (uid, kind, slug, position, locks.get(slug) if kind == "mod" else None,
                   version, _encode(pin) if pin else None)


def save_draft(c: Connection, uid: int, state: dict, *, expected=None) -> None:
    """Persist only the pack fields. Stale pins disappear with their components."""
    begin_edit(c, uid, expected)
    editable(state)
    items = {row[1:3]: row for row in _item_rows(uid, state)}
    tags = state.get("pack_tags", [])
    if len(tags) > 5 or len(tags) != len(set(tags)):
        raise HTTPException(422, "草稿最多可设置 5 个不重复的标签")
    c.execute("""INSERT INTO pack_drafts(uid,last,stamp,origin,history) VALUES(?,?,?,?,?)
                 ON CONFLICT(uid) DO UPDATE SET last=excluded.last,stamp=excluded.stamp,
                 origin=excluded.origin,history=excluded.history
                 WHERE (last,stamp,origin,history) IS NOT
                       (excluded.last,excluded.stamp,excluded.origin,excluded.history)""",
              (uid, state.get("last", ""), state.get("stamp"),
               _encode(state["origin"]) if "origin" in state else None,
               _encode(state.get("history", [])[-30:])))
    # Delete changed slots before inserting, so component/lock reordering never
    # collides with the old unique positions. A tags-only edit leaves pins intact.
    old = {tuple(row[1:3]): tuple(row) for row in c.execute(
        "SELECT uid,kind,slug,position,lock_order,version_id,pin FROM pack_draft_items WHERE uid=?", (uid,))}
    c.executemany("DELETE FROM pack_draft_items WHERE uid=? AND kind=? AND slug=?",
                  (row[:3] for key, row in old.items() if items.get(key) != row))
    c.executemany("""INSERT INTO pack_draft_items(uid,kind,slug,position,lock_order,version_id,pin)
                     VALUES(?,?,?,?,?,?,?)""",
                  (row for key, row in items.items() if old.get(key) != row))
    if tags != [row[0] for row in c.execute(
            "SELECT tag FROM pack_draft_tags WHERE uid=? ORDER BY position", (uid,))]:
        c.execute("DELETE FROM pack_draft_tags WHERE uid=?", (uid,))
        c.executemany("INSERT INTO pack_draft_tags(uid,position,tag) VALUES(?,?,?)",
                      ((uid, pos, tag) for pos, tag in enumerate(tags)))


def preserve_releases(c: Connection, changed: dict) -> None:
    """Pin unversioned selections before replacing their shared release metadata."""
    c.executemany("""UPDATE pack_draft_items SET version_id=?,pin=?
                     WHERE kind='mod' AND slug=? AND pin IS NULL""",
                  ((entry.get("id"), _encode(entry), slug) for slug, entry in changed.items()))
