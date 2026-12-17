"""One-use pack previews bound to the account, conversation and draft version."""
import hashlib
import json
import secrets
import time
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from atlas.ai.conversations import storage as ai_conversations
from atlas.packs import service as pack_service
from backend.database.migrations import schema


def state(draft):
    return {**pack_service.packed_draft(draft), "history": draft["history"], "last": draft.get("last", "")}


def version(draft):
    return hashlib.sha256(json.dumps(state(draft), sort_keys=True).encode()).hexdigest()


def preview(before, after, entries, changes):
    token = secrets.token_hex(16)
    def delta(key):
        return {"added": [k for k in after.get(key, []) if k not in before.get(key, [])],
                "removed": [k for k in before.get(key, []) if k not in after.get(key, [])]}
    data = {"id": token, "state": "pending", "changes": changes,
            "mods": delta("mods"), "locks": delta("locks"), "shaders": delta("shaders")}
    plan = (token, before.get("thread_id", "main"), version(before), int(time.time()) + 1800,
            json.dumps({"pack": state(after), "entries": entries}))
    return data, plan


def store(c, uid, plan):
    c.execute("DELETE FROM assistant_plans WHERE expires<?", (int(time.time()),))
    c.execute("INSERT INTO assistant_plans VALUES(?,?,?,?,?,?)", (uid, *plan))


class Decision(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    action: Literal["apply", "discard", "undo"]


def install(app, db, current, draft):
    with db.connect() as c:
        schema(c, "assistant_plans", 1, """CREATE TABLE IF NOT EXISTS assistant_plans(
            uid INTEGER NOT NULL, id TEXT NOT NULL, tid TEXT NOT NULL,
            version TEXT NOT NULL, expires INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(uid, id),
            FOREIGN KEY(uid,tid) REFERENCES ai_conversations(uid,tid) ON DELETE CASCADE);""")

    @app.post("/api/assistant/decision")
    def decide(b: Decision, user=Depends(current)):
        uid = user["id"]
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s = draft(c, user)
            tid = ai_conversations.active_id(c, uid)
            record = c.execute("SELECT version,expires,data FROM assistant_plans WHERE uid=? AND id=? AND tid=?",
                               (uid, b.id, tid)).fetchone()
            meta = ai_conversations.decision_metadata(c, uid, tid, b.id)
            expected = "applied" if b.action == "undo" else "pending"
            if not record or not meta or meta["plan"]["state"] != expected:
                raise HTTPException(409, "该预览已失效或不在当前会话中。")
            if b.action != "discard":
                if record[1] < time.time() or record[0] != version(s):
                    raise HTTPException(409, "操作已过期或草稿已有变化，请重新预览。")
                previous = state(s)
                data = json.loads(record[2])
                for key in ("origin", "pins"):
                    s.pop(key, None)
                s.update(data["pack"])
                if data["entries"]:
                    service = app.state.catalog_service
                    current_catalog = service.list_cached(c)
                    for entry in data["entries"]:
                        slug = entry["slug"]
                        old = current_catalog.get(slug)
                        if slug in previous["mods"] and old and old["id"] != entry["id"]:
                            previous.setdefault("pins", {}).setdefault(slug, old)
                    service.save_entries(c, data["entries"])
                if b.action == "apply":
                    from atlas.packs.rules import require_valid
                    require_valid(app.state.catalog_service.list_cached(c) | s.get("pins",{}),s["mods"])
                pack_service.save_draft(c, uid, s)
                if b.action == "apply":
                    meta["plan"]["state"] = "applied"
                    answer = "已应用到整合包草稿。"
                    # A later edit must not cause this button to undo someone else's work.
                    c.execute("UPDATE assistant_plans SET version=?,expires=?,data=? WHERE uid=? AND id=?",
                              (version(draft(c, user)), int(time.time()) + 1800,
                               json.dumps({"pack": previous, "entries": []}), uid, b.id))
                else:
                    meta["plan"]["state"] = "undone"
                    answer = "已撤销这次草稿修改。"
            else:
                meta["plan"]["state"] = "discarded"
                answer = "已放弃这次修改。"
            if b.action != "apply":
                c.execute("DELETE FROM assistant_plans WHERE uid=? AND id=?", (uid, b.id))
            ai_conversations.update_decision(c, uid, tid, meta, answer)
            return {"state": meta["plan"]["state"]}
