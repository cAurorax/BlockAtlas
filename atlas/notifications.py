"""Unified global notification center aggregating social and post activity."""
from __future__ import annotations

from fastapi import Depends

from backend.security import now

SCHEMA = """
CREATE TABLE IF NOT EXISTS notification_reads (
 uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 last_seen TEXT NOT NULL
);
"""


def install(app, db, current):
    with db.connect() as c:
        c.executescript(SCHEMA)

    @app.get("/api/notifications")
    def list_notifications(u=Depends(current)):
        uid = u["id"]
        with db.connect() as c:
            row = c.execute(
                "SELECT last_seen FROM notification_reads WHERE uid=?",
                (uid,),
            ).fetchone()
            last_seen = row["last_seen"] if row else ""

            items: list[dict] = []
            counts = {"friends": 0, "invites": 0, "chat": 0, "activity": 0}

            # 1. Pending incoming friend requests (always unread until handled)
            for r in c.execute(
                """SELECT f.id, f.requester, f.created_at, u.nickname
                   FROM friends f JOIN users u ON u.id = f.requester
                   WHERE f.receiver=? AND f.status='pending'
                   ORDER BY f.id DESC LIMIT 20""",
                (uid,),
            ):
                counts["friends"] += 1
                items.append(
                    {
                        "id": f"friend-{r['id']}",
                        "kind": "friend_request",
                        "category": "social",
                        "title": f"{r['nickname']} 请求加你为好友",
                        "body": "前往好友页同意或忽略申请",
                        "created_at": r["created_at"],
                        "unread": True,
                        "action": {"view": "friends"},
                    }
                )

            # 2. Unread DMs & pending co-op invites
            for r in c.execute(
                """SELECT c.id, c.sender, c.kind, c.body, c.status, c.created_at, c.read_at, u.nickname
                   FROM chat c JOIN users u ON u.id = c.sender
                   WHERE c.receiver=? AND (c.read_at IS NULL OR (c.kind='invite' AND c.status='pending'))
                   ORDER BY c.id DESC LIMIT 25""",
                (uid,),
            ):
                is_invite = r["kind"] == "invite" and r["status"] == "pending"
                if is_invite:
                    counts["invites"] += 1
                    title = f"{r['nickname']} 发来联机邀请"
                else:
                    counts["chat"] += 1
                    title = (
                        f"{r['nickname']} 分享了一个整合包"
                        if r["kind"] == "pack"
                        else f"{r['nickname']} 发来私聊消息"
                    )
                items.append(
                    {
                        "id": f"chat-{r['id']}",
                        "kind": "invite" if is_invite else "dm",
                        "category": "social",
                        "title": title,
                        "body": (r["body"] or "")[:60],
                        "created_at": r["created_at"],
                        "unread": True,
                        "action": {"view": "friends", "chat_uid": r["sender"], "chat_name": r["nickname"]},
                    }
                )

            # 3. Unread group room messages
            for r in c.execute(
                """SELECT m.room, rm.name, count(*) AS cnt, max(m.created_at) AS latest_at
                   FROM room_members mbr
                   JOIN rooms rm ON rm.id = mbr.room
                   JOIN room_messages m ON m.room = mbr.room
                   LEFT JOIN room_reads rr ON rr.room = mbr.room AND rr.uid = mbr.uid
                   WHERE mbr.uid=? AND m.sender != ? AND m.id > coalesce(rr.last_read, 0)
                   GROUP BY m.room, rm.name
                   ORDER BY latest_at DESC LIMIT 15""",
                (uid, uid),
            ):
                counts["chat"] += int(r["cnt"])
                items.append(
                    {
                        "id": f"room-{r['room']}",
                        "kind": "room",
                        "category": "social",
                        "title": f"群聊「{r['name']}」有 {r['cnt']} 条新消息",
                        "body": "点击进入好友页打开群聊",
                        "created_at": r["latest_at"],
                        "unread": True,
                        "action": {"view": "friends", "room_id": r["room"]},
                    }
                )

            # 4. Comments on my posts
            for r in c.execute(
                """SELECT cm.id, cm.post_id, cm.content, cm.created_at, u.nickname
                   FROM comments cm
                   JOIN posts p ON p.id = cm.post_id
                   JOIN users u ON u.id = cm.user_id
                   WHERE p.user_id=? AND cm.user_id != ? AND p.hidden=0
                   ORDER BY cm.id DESC LIMIT 20""",
                (uid, uid),
            ):
                unread = not last_seen or r["created_at"] > last_seen
                if unread:
                    counts["activity"] += 1
                items.append(
                    {
                        "id": f"comment-{r['id']}",
                        "kind": "comment",
                        "category": "activity",
                        "title": f"{r['nickname']} 评论了你的帖子",
                        "body": (r["content"] or "")[:60],
                        "created_at": r["created_at"],
                        "unread": unread,
                        "action": {"view": "post", "post_id": r["post_id"]},
                    }
                )

            # 5. Trials on my published packs
            for r in c.execute(
                """SELECT t.vid, t.uid AS tester_id, t.outcome, t.note, t.stamp, u.nickname, pv.pid, pv.rev
                   FROM pack_trials t
                   JOIN pack_versions pv ON pv.id = t.vid
                   JOIN posts p ON p.id = pv.pid
                   JOIN users u ON u.id = t.uid
                   WHERE p.user_id=? AND t.uid != ? AND p.hidden=0
                   ORDER BY t.stamp DESC LIMIT 20""",
                (uid, uid),
            ):
                unread = not last_seen or r["stamp"] > last_seen
                if unread:
                    counts["activity"] += 1
                items.append(
                    {
                        "id": f"trial-{r['vid']}-{r['tester_id']}",
                        "kind": "trial",
                        "category": "activity",
                        "title": f"{r['nickname']} 提交了整包 v{r['rev']} 实测：{r['outcome']}",
                        "body": (r["note"] or "")[:60],
                        "created_at": r["stamp"],
                        "unread": unread,
                        "action": {"view": "post", "post_id": r["pid"]},
                    }
                )

            items.sort(key=lambda x: x["created_at"] or "", reverse=True)
            trimmed = items[:40]
            unread_count = sum(1 for item in trimmed if item["unread"])
            return {
                "unread_count": unread_count,
                "counts": counts,
                "last_seen": last_seen,
                "items": trimmed,
            }

    @app.post("/api/notifications/read-all")
    def mark_all_read(u=Depends(current)):
        stamp = now()
        with db.connect() as c:
            c.execute(
                "INSERT INTO notification_reads(uid, last_seen) VALUES(?,?) "
                "ON CONFLICT(uid) DO UPDATE SET last_seen=excluded.last_seen",
                (u["id"], stamp),
            )
            return {"ok": True, "last_seen": stamp}
