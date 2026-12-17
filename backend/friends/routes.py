"""Player lookup, public profiles and friendship requests."""

from fastapi import Depends, FastAPI, HTTPException, Query

from backend.auth.security import now
from backend.core.models import FriendDecision, FriendInput
from backend.database.connection import Database, literal_pattern


def register_friend_routes(app: FastAPI, db: Database, current_user) -> None:
    user_dependency = Depends(current_user)

    @app.get("/api/users/search")
    def search_users(q: str = Query("", max_length=30), user=user_dependency):
        pattern = literal_pattern(q)
        with db.connect() as con:
            return [
                dict(r)
                for r in con.execute(
                    "SELECT id,username,nickname FROM users WHERE disabled=0 AND role='user' AND id!=? AND (username LIKE ? ESCAPE '!' OR nickname LIKE ? ESCAPE '!') LIMIT 30",
                    (user["id"], pattern, pattern),
                )
            ]

    @app.get("/api/players/{uid}")
    def player_home(uid: int, user=user_dependency):
        with db.connect() as con:
            player = con.execute(
                "SELECT id,nickname,username FROM users WHERE id=? AND role='user' AND disabled=0", (uid,)
            ).fetchone()
            if player is None:
                raise HTTPException(404, "玩家不存在或已停用")
            row = con.execute(
                "SELECT id,requester,status FROM friends WHERE (requester=? AND receiver=?) OR (requester=? AND receiver=?)",
                (user["id"], uid, uid, user["id"]),
            ).fetchone()
            relationship = (
                "self"
                if uid == user["id"]
                else "none"
                if not row
                else "accepted"
                if row["status"] == "accepted"
                else "outgoing"
                if row["requester"] == user["id"]
                else "incoming"
            )
            return dict(player) | {"relationship": relationship, "friend_id": row["id"] if row else None}

    @app.get("/api/friends")
    def list_friends(user=user_dependency):
        with db.connect() as con:
            return [
                dict(r)
                for r in con.execute(
                    "SELECT f.*,u.id AS other_id,u.nickname,u.username FROM friends f JOIN users u ON u.id=CASE WHEN f.requester=? THEN f.receiver ELSE f.requester END WHERE f.requester=? OR f.receiver=? ORDER BY f.id DESC",
                    (user["id"], user["id"], user["id"]),
                )
            ]

    @app.post("/api/friends", status_code=201)
    def request_friend(body: FriendInput, user=user_dependency):
        if body.user_id == user["id"]:
            raise HTTPException(422, "不能添加自己")
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if not con.execute(
                "SELECT 1 FROM users WHERE id=? AND disabled=0 AND role='user'",
                (body.user_id,),
            ).fetchone():
                raise HTTPException(404, "用户不存在")
            existing = con.execute(
                "SELECT 1 FROM friends WHERE (requester=? AND receiver=?) OR (requester=? AND receiver=?)",
                (user["id"], body.user_id, body.user_id, user["id"]),
            ).fetchone()
            if existing:
                raise HTTPException(409, "已是好友或已有待处理申请")
            fid = con.execute(
                "INSERT INTO friends(requester,receiver,created_at) VALUES(?,?,?)",
                (user["id"], body.user_id, now()),
            ).lastrowid
            return {"id": fid}

    @app.put("/api/friends/{friend_id}")
    def decide_friend(friend_id: int, body: FriendDecision, user=user_dependency):
        # Validate ownership and pending state in the mutation itself. Two
        # clients can submit opposing decisions from the same notification.
        change = "UPDATE friends SET status='accepted'" if body.action == "accept" else "DELETE FROM friends"
        with db.connect() as con:
            result = con.execute(
                change + " WHERE id=? AND receiver=? AND status='pending'",
                (friend_id, user["id"]),
            )
            if result.rowcount != 1:
                raise HTTPException(403, "只能处理自己收到的待确认申请")
            return {"ok": True}

    @app.delete("/api/friends/{friend_id}")
    def remove_friend(friend_id: int, user=user_dependency):
        with db.connect() as con:
            result = con.execute(
                "DELETE FROM friends WHERE id=? AND (requester=? OR receiver=?)",
                (friend_id, user["id"], user["id"]),
            )
            if result.rowcount != 1:
                raise HTTPException(404, "好友关系不存在")
            return {"ok": True}
