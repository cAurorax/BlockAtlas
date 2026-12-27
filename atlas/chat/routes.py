"""Friend chat: plain messages, whole-draft sharing, and co-op invites.

Shared cards resolve to immutable server-side snapshots. Accepting a card
creates a personal preset without replacing or merging the recipient's draft.
"""
import json
from contextlib import contextmanager
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from atlas.packs import presets as pack_presets
from backend.auth.security import now
from backend.core.policy import friends
from backend.database.migrations import schema

from .shares import ChatShares

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat(
 id INTEGER PRIMARY KEY,
 sender INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 receiver INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 kind TEXT NOT NULL,
 body TEXT NOT NULL DEFAULT '',
 payload TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_chat_pair ON chat(sender,receiver,id);
CREATE INDEX IF NOT EXISTS idx_chat_inbox ON chat(receiver,read_at);
CREATE TABLE IF NOT EXISTS rooms(
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL,
 owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS room_members(
 room INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 joined_at TEXT NOT NULL,
 PRIMARY KEY(room,uid)
);
CREATE TABLE IF NOT EXISTS room_messages(
 id INTEGER PRIMARY KEY,
 room INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
 sender INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 kind TEXT NOT NULL,
 body TEXT NOT NULL DEFAULT '',
 payload TEXT NOT NULL DEFAULT '{}',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_room_msg ON room_messages(room,id);
CREATE TABLE IF NOT EXISTS room_reads(
 room INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 last_read INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(room,uid)
);
"""


class Text(BaseModel):
    body: str = Field(min_length=1, max_length=65536)  # Includes forwarded assistant replies.

    @field_validator("body")
    @classmethod
    def non_blank_body(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("消息内容不能为空")
        return text


class Invite(BaseModel):
    address: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=200)

    @field_validator("address")
    @classmethod
    def non_blank_address(cls, value: str) -> str:
        address = value.strip()
        if not address:
            raise ValueError("请填写联机地址")
        return address


class Reply(BaseModel):
    action: Literal["accept", "decline"]


class Fill(BaseModel):
    slugs: list[str] = Field(default_factory=list, max_length=100)


class Room(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    members: list[int] = Field(default_factory=list, max_length=20)


class RoomAdd(BaseModel):
    uid: int


def install(app, db, current, all_mods, draft_of, merge_shared):
    with db.connect() as con:
        schema(con, "chat", 1, SCHEMA)

    @contextmanager
    def write():
        # Validate permissions and mutate state under the same SQLite lock.
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            yield con

    shares = ChatShares(app.state, all_mods, draft_of, merge_shared)

    def share_current(con, user, target, *, room=False):
        uid = user["id"]
        card, frozen = shares.snapshot(con, user, room=room)
        if room:
            row = room_say(con, target, uid, "pack", "分享了一个整合包", card)
        else:
            row = insert(con, uid, target, "pack", "分享了一个整合包", card)
        con.execute("INSERT INTO pack_shares(chat_id,room_message_id,data) VALUES(?,?,?)",
                    (None if room else row["id"], row["id"] if room else None,
                     json.dumps(frozen, ensure_ascii=False)))
        return out(row, uid)

    def incoming(con, user, uid, mid, kinds, missing="这个整合包分享不存在"):
        sender = guard(con, user, uid)
        row = con.execute(
            "SELECT * FROM chat WHERE id=? AND sender=? AND receiver=?",
            (mid, uid, user["id"]),
        ).fetchone()
        if not row or row["kind"] not in kinds:
            raise HTTPException(404, missing)
        return sender, row

    def peer(con, uid):
        row = con.execute("SELECT id,nickname,username FROM users WHERE id=?", (uid,)).fetchone()
        if not row:
            raise HTTPException(404, "玩家不存在")
        return dict(row)

    def guard(con, user, uid):
        if uid == user["id"]:
            raise HTTPException(422, "不能和自己聊天")
        other = peer(con, uid)
        if not friends(con, user["id"], uid):
            raise HTTPException(403, "只有好友之间可以聊天")
        return other

    def insert(con, sender, receiver, kind, body="", payload=None, status=""):
        con.execute(
            "INSERT INTO chat(sender,receiver,kind,body,payload,status,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (sender, receiver, kind, body, json.dumps(payload or {}, ensure_ascii=False), status, now()),
        )
        return con.execute("SELECT * FROM chat WHERE id=last_insert_rowid()").fetchone()

    @app.get("/api/chat/threads")
    def threads(user=Depends(current)):
        with db.connect() as con:
            rows = con.execute(
                "SELECT id,requester,receiver FROM friends WHERE status='accepted'"
                " AND (requester=? OR receiver=?)",
                (user["id"], user["id"]),
            ).fetchall()
            out = []
            for row in rows[:50]:
                uid = row["receiver"] if row["requester"] == user["id"] else row["requester"]
                info = con.execute("SELECT id,nickname,username FROM users WHERE id=?", (uid,)).fetchone()
                if not info:
                    continue
                last = con.execute(
                    "SELECT * FROM chat WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?)"
                    " ORDER BY id DESC LIMIT 1",
                    (user["id"], uid, uid, user["id"]),
                ).fetchone()
                unread = con.execute(
                    "SELECT count(*) FROM chat WHERE sender=? AND receiver=? AND read_at IS NULL",
                    (uid, user["id"]),
                ).fetchone()[0]
                out.append(
                    {
                        "user": dict(info),
                        "unread": unread,
                        "last": ({"kind": last["kind"], "body": last["body"], "created_at": last["created_at"]}
                                 if last else None),
                    }
                )
            out.sort(key=lambda t: (t["last"] or {}).get("created_at") or "", reverse=True)
            return out

    @app.get("/api/chat/{uid}")
    def history(uid: int, user=Depends(current)):
        with db.connect() as con:
            other = guard(con, user, uid)
            rows = con.execute(
                "SELECT m.*,r.preset_id FROM chat m LEFT JOIN pack_shares s ON s.chat_id=m.id "
                "LEFT JOIN pack_receipts r ON r.share_id=s.id AND r.uid=? "
                "WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?) ORDER BY m.id DESC LIMIT 80",
                (user["id"], user["id"], uid, uid, user["id"]),
            ).fetchall()
            con.execute(
                "UPDATE chat SET read_at=? WHERE receiver=? AND sender=? AND read_at IS NULL AND id<=?",
                (now(), user["id"], uid, rows[0]["id"] if rows else 0),
            )
            return {"friend": other, "messages": [out(r, user["id"]) for r in reversed(rows)]}

    @app.post("/api/chat/{uid}")
    def send(uid: int, body: Text, user=Depends(current)):
        with write() as con:
            guard(con, user, uid)
            return out(insert(con, user["id"], uid, "text", body.body), user["id"])

    @app.post("/api/chat/{uid}/pack")
    def share_pack(uid: int, user=Depends(current)):
        with write() as con:
            guard(con, user, uid)
            return share_current(con, user, uid)

    @app.post("/api/chat/{uid}/invite")
    def invite(uid: int, body: Invite, user=Depends(current)):
        with write() as con:
            guard(con, user, uid)
            payload = {"address": body.address, "note": body.note.strip()}
            row = insert(con, user["id"], uid, "invite", "邀请一起玩", payload, status="pending")
            return out(row, user["id"])

    @app.post("/api/chat/{uid}/invite/{mid}/respond")
    def respond(uid: int, mid: int, body: Reply, user=Depends(current)):
        with write() as con:
            _, row = incoming(con, user, uid, mid, ("invite",), "邀请不存在")
            if row["status"] != "pending":
                raise HTTPException(409, "这条邀请已经处理过了")
            con.execute(
                "UPDATE chat SET status=?, read_at=coalesce(read_at,?) WHERE id=?",
                ("accepted" if body.action == "accept" else "declined", now(), mid),
            )
            return {"status": body.action}

    @app.post("/api/chat/{uid}/pack/{mid}/import")
    def import_pack(uid: int, mid: int, user=Depends(current)):
        with write() as con:
            sender, row = incoming(con, user, uid, mid, ("pack",))
            return pack_presets.receive_share(con, user["id"], row, sender, True, all_mods)

    @app.get("/api/chat/{uid}/pack/{mid}/compare")
    def compare_pack(uid: int, mid: int, user=Depends(current)):
        with db.connect() as con:
            _, row = incoming(con, user, uid, mid, ("pack", "conflict"))
            return shares.pack_diff(con, user, json.loads(row["payload"] or "{}"))

    @app.post("/api/chat/{uid}/pack/{mid}/fill")
    def fill_pack(uid: int, mid: int, body: Fill, user=Depends(current)):
        with write() as con:
            _, row = incoming(con, user, uid, mid, ("pack", "conflict"))
            payload = json.loads(row["payload"] or "{}")
            return shares.fill_pick(con, user, payload, body.slugs, payload.get("label") or "好友分享")

    @app.post("/api/chat/{uid}/conflict/{mid}/import")
    def import_conflict_card(uid: int, mid: int, user=Depends(current)):
        with write() as con:
            _, row = incoming(con, user, uid, mid, ("conflict",), "这份冲突报告不存在")
            payload = json.loads(row["payload"] or "{}")
            return shares.import_conflict(con, user, payload, "冲突报告")

    @app.post("/api/chat/{uid}/pin/{mid}")
    def pin_message(uid: int, mid: int, user=Depends(current)):
        with write() as con:
            guard(con, user, uid)
            row = con.execute(
                "SELECT * FROM chat WHERE id=? AND ((sender=? AND receiver=?)"
                " OR (sender=? AND receiver=?))",
                (mid, user["id"], uid, uid, user["id"]),
            ).fetchone()
            if not row:
                raise HTTPException(404, "消息不存在")
            payload = json.loads(row["payload"] or "{}")
            payload["pinned"] = not payload.get("pinned")
            con.execute(
                "UPDATE chat SET payload=? WHERE id=?",
                (json.dumps(payload, ensure_ascii=False), mid),
            )
            updated = con.execute("SELECT * FROM chat WHERE id=?", (mid,)).fetchone()
            return out(updated, user["id"])

    def room_of(con, rid, uid, owner_only=False):
        room = con.execute("SELECT * FROM rooms WHERE id=?", (rid,)).fetchone()
        if not room:
            raise HTTPException(404, "群聊不存在")
        if not con.execute("SELECT 1 FROM room_members WHERE room=? AND uid=?", (rid, uid)).fetchone():
            raise HTTPException(403, "你不在这个群聊里")
        if owner_only and room["owner"] != uid:
            raise HTTPException(403, "只有群主可以操作")
        return dict(room)

    def room_message(con, rid, uid, mid, kinds=None, missing="这个整合包分享不存在"):
        room_of(con, rid, uid)
        row = con.execute(
            "SELECT * FROM room_messages WHERE id=? AND room=?", (mid, rid)
        ).fetchone()
        if not row or (kinds and row["kind"] not in kinds):
            raise HTTPException(404, missing)
        return row

    def room_members(con, rid):
        return [
            dict(r)
            for r in con.execute(
                "SELECT u.id,u.nickname,u.username FROM room_members m JOIN users u ON u.id=m.uid"
                " WHERE m.room=? ORDER BY m.joined_at",
                (rid,),
            )
        ]

    def room_say(con, rid, sender, kind, body="", payload=None):
        con.execute(
            "INSERT INTO room_messages(room,sender,kind,body,payload,created_at) VALUES(?,?,?,?,?,?)",
            (rid, sender, kind, body, json.dumps(payload or {}, ensure_ascii=False), now()),
        )
        return con.execute("SELECT * FROM room_messages WHERE id=last_insert_rowid()").fetchone()

    def out(row, me):
        message = dict(row)
        message["payload"] = json.loads(message.get("payload") or "{}")
        message["mine"] = message["sender"] == me
        if "receiver" in message:
            message["unread"] = message["receiver"] == me and not message["read_at"]
        return message

    def unread(con, rid, uid):
        return con.execute(
            "SELECT count(*) FROM room_messages WHERE room=? AND sender<>? AND id>coalesce("
            "(SELECT last_read FROM room_reads WHERE room=? AND uid=?),0)",
            (rid, uid, rid, uid),
        ).fetchone()[0]

    @app.post("/api/rooms", status_code=201)
    def create_room(body: Room, user=Depends(current)):
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "请给群聊起个名字")
        with write() as con:
            members = []
            for uid in dict.fromkeys(int(x) for x in body.members):
                if uid == user["id"]:
                    continue
                peer(con, uid)
                if not friends(con, user["id"], uid):
                    raise HTTPException(403, "只能邀请好友加入群聊")
                members.append(uid)
            rid = con.execute(
                "INSERT INTO rooms(name,owner,created_at) VALUES(?,?,?)", (name, user["id"], now())
            ).lastrowid
            for uid in [user["id"]] + members:
                con.execute("INSERT INTO room_members(room,uid,joined_at) VALUES(?,?,?)", (rid, uid, now()))
            return {"id": rid, "name": name}

    @app.get("/api/rooms")
    def my_rooms(user=Depends(current)):
        with db.connect() as con:
            rows = con.execute(
                "SELECT r.* FROM rooms r JOIN room_members m ON m.room=r.id WHERE m.uid=?"
                " ORDER BY r.id DESC",
                (user["id"],),
            ).fetchall()
            out_rows = []
            for room in rows:
                members = room_members(con, room["id"])
                last = con.execute(
                    "SELECT * FROM room_messages WHERE room=? ORDER BY id DESC LIMIT 1", (room["id"],)
                ).fetchone()
                out_rows.append(
                    {
                        "id": room["id"],
                        "name": room["name"],
                        "owner": room["owner"],
                        "members": members,
                        "unread": unread(con, room["id"], user["id"]),
                        "last": ({"kind": last["kind"], "body": last["body"], "created_at": last["created_at"]}
                                 if last else None),
                    }
                )
            return out_rows

    @app.get("/api/rooms/{rid}")
    def room_history(rid: int, user=Depends(current)):
        with db.connect() as con:
            room = room_of(con, rid, user["id"])
            members = room_members(con, rid)
            rows = con.execute(
                "SELECT m.*,r.preset_id,u.nickname AS sender_name FROM room_messages m "
                "JOIN users u ON u.id=m.sender LEFT JOIN pack_shares s ON s.room_message_id=m.id "
                "LEFT JOIN pack_receipts r ON r.share_id=s.id AND r.uid=? "
                "WHERE m.room=? ORDER BY m.id DESC LIMIT 80", (user["id"], rid)
            ).fetchall()
            newest = rows[0]["id"] if rows else 0
            con.execute(
                "INSERT INTO room_reads(room,uid,last_read) VALUES(?,?,?)"
                " ON CONFLICT(room,uid) DO UPDATE SET last_read=max(last_read,excluded.last_read)",
                (rid, user["id"], newest),
            )
            return {
                "room": {
                    "id": room["id"],
                    "name": room["name"],
                    "owner": room["owner"],
                    "members": members,
                },
                "messages": [out(r, user["id"]) for r in reversed(rows)],
            }

    @app.post("/api/rooms/{rid}")
    def room_send(rid: int, body: Text, user=Depends(current)):
        with write() as con:
            room_of(con, rid, user["id"])
            return out(room_say(con, rid, user["id"], "text", body.body), user["id"])

    @app.post("/api/rooms/{rid}/pack")
    def room_share(rid: int, user=Depends(current)):
        with write() as con:
            room_of(con, rid, user["id"])
            return share_current(con, user, rid, room=True)

    @app.post("/api/rooms/{rid}/invite")
    def room_invite(rid: int, body: Invite, user=Depends(current)):
        with write() as con:
            room_of(con, rid, user["id"])
            payload = {"address": body.address, "note": body.note.strip()}
            return out(room_say(con, rid, user["id"], "invite", "邀请一起玩", payload), user["id"])

    @app.post("/api/rooms/{rid}/conflict/{mid}/import")
    def room_import_conflict(rid: int, mid: int, user=Depends(current)):
        with write() as con:
            row = room_message(con, rid, user["id"], mid, ("conflict",), "这份冲突报告不存在")
            payload = json.loads(row["payload"] or "{}")
            return shares.import_conflict(con, user, payload, "群聊冲突报告")

    @app.post("/api/rooms/{rid}/pin/{mid}")
    def room_pin(rid: int, mid: int, user=Depends(current)):
        with write() as con:
            row = room_message(con, rid, user["id"], mid, missing="消息不存在")
            payload = json.loads(row["payload"] or "{}")
            payload["pinned"] = not payload.get("pinned")
            con.execute(
                "UPDATE room_messages SET payload=? WHERE id=?",
                (json.dumps(payload, ensure_ascii=False), mid),
            )
            updated = con.execute("SELECT * FROM room_messages WHERE id=?", (mid,)).fetchone()
            return out(updated, user["id"])

    @app.post("/api/rooms/{rid}/pack/{mid}/import")
    def room_import(rid: int, mid: int, user=Depends(current)):
        with write() as con:
            row = room_message(con, rid, user["id"], mid, ("pack",))
            if row["sender"] == user["id"]:
                raise HTTPException(404, "这个整合包分享不存在")
            sender = peer(con, row["sender"])
            return pack_presets.receive_share(con, user["id"], row, sender,
                                              friends(con, user["id"], row["sender"]), all_mods)

    @app.get("/api/rooms/{rid}/pack/{mid}/compare")
    def room_compare(rid: int, mid: int, user=Depends(current)):
        with db.connect() as con:
            row = room_message(con, rid, user["id"], mid, ("pack", "conflict"))
            return shares.pack_diff(con, user, json.loads(row["payload"] or "{}"))

    @app.post("/api/rooms/{rid}/pack/{mid}/fill")
    def room_fill(rid: int, mid: int, body: Fill, user=Depends(current)):
        with write() as con:
            row = room_message(con, rid, user["id"], mid, ("pack", "conflict"))
            payload = json.loads(row["payload"] or "{}")
            return shares.fill_pick(con, user, payload, body.slugs, payload.get("label") or "群聊分享")

    @app.post("/api/rooms/{rid}/members")
    def room_add(rid: int, body: RoomAdd, user=Depends(current)):
        with write() as con:
            room_of(con, rid, user["id"], owner_only=True)
            peer(con, body.uid)
            if not friends(con, user["id"], body.uid):
                raise HTTPException(403, "只能邀请好友加入群聊")
            if con.execute("SELECT 1 FROM room_members WHERE room=? AND uid=?", (rid, body.uid)).fetchone():
                raise HTTPException(409, "对方已经在群里了")
            con.execute("INSERT INTO room_members(room,uid,joined_at) VALUES(?,?,?)", (rid, body.uid, now()))
            return {"ok": True}

    @app.post("/api/rooms/{rid}/leave")
    def room_leave(rid: int, user=Depends(current)):
        with write() as con:
            room = room_of(con, rid, user["id"])
            if room["owner"] == user["id"]:
                raise HTTPException(422, "群主不能直接退出，请先把群聊交给别人或等其他人退出")
            con.execute("DELETE FROM room_members WHERE room=? AND uid=?", (rid, user["id"]))
            return {"ok": True}
