"""Real HTTP authorization, paging and conflicting friend actions on a disposable community."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from backend.auth.security import expires, now, token_hash
from backend.main import create_app


def headers(uid):
    return {"Authorization": f"Bearer session-{uid}"}


@pytest.fixture
def community(tmp_path):
    app = create_app(tmp_path / "community")
    with app.state.db.connect() as db:
        for uid in range(1, 24):
            name = "literal_%!" if uid == 2 else f"player{uid}"
            db.execute(
                "INSERT INTO users(id, username, nickname, password, role, created_at, last_active) "
                "VALUES(?,?,?,?,?,?,?)",
                (uid, f"account{uid}", name, "", "admin" if uid == 1 else "user", now(), now()),
            )
        db.executemany(
            "INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
            [(token_hash(f"session-{uid}"), uid, expires()) for uid in range(1, 5)],
        )
    with TestClient(app) as client:
        yield client


def test_admin_paging_and_account_lifetime(community):
    client = community
    admin = headers(1)
    base = "/api/admin/users"
    assert client.get(base, headers=headers(2)).status_code == 403
    first = client.get(base, headers=admin).json()
    second = client.get(base, params={"page": 2}, headers=admin).json()
    assert first["total"] == second["total"] == 23
    assert [u["id"] for u in first["items"] + second["items"]] == list(range(1, 24))
    assert all("password" not in u for u in first["items"])
    assert client.get(base, params={"page": 3}, headers=admin).json()["items"] == []
    for path in (base, "/api/users/search"):
        result = client.get(path, params={"q": "_%!"}, headers=admin).json()
        rows = result["items"] if path == base else result
        assert [row["id"] for row in rows] == [2]
    for uid, status in [(1, 403), (999, 404)]:
        assert (
            client.put(f"{base}/{uid}/status", json={"enabled": False}, headers=admin).status_code == status
        )
        assert client.delete(f"{base}/{uid}", headers=admin).status_code == status

    assert client.put(f"{base}/2/status", json={"enabled": False}, headers=admin).is_success
    assert client.get("/api/auth/me", headers=headers(2)).status_code == 401
    assert client.get("/api/players/2", headers=headers(3)).status_code == 404
    assert client.put(f"{base}/2/status", json={"enabled": True}, headers=admin).is_success
    assert client.get("/api/auth/me", headers=headers(2)).status_code == 401
    assert client.delete(f"{base}/2", headers=admin).is_success
    assert client.get("/api/admin/stats", headers=admin).json()["counts"]["users"] == 22
    audit = client.get("/api/admin/audit", headers=admin).json()
    assert [r["action"] for r in audit] == ["delete_user", "enable_user", "disable_user"]


def test_word_filtering_and_moderated_visibility(community):
    client = community
    admin = headers(1)
    words = "/api/admin/words"
    assert client.post(words, headers=admin, json={"word": "  "}).status_code == 422
    assert client.post(words, headers=admin, json={"word": " 观察 "}).status_code == 201
    assert "观察" in client.get(words, headers=admin).json()
    post = client.post("/api/posts", headers=headers(2), json={"title": "观察", "content": "普通"}).json()
    assert post["title"] == "**"
    path = "/api/admin/posts/" + str(post["id"]) + "/status"
    assert client.put(path, headers=headers(4), json={"enabled": False}).status_code == 403
    for enabled, expected in [(False, 404), (True, 200)]:
        assert client.put(path, headers=admin, json={"enabled": enabled}).is_success
        assert client.get(f"/api/posts/{post['id']}", headers=headers(3)).status_code == expected
    assert client.delete(words, headers=admin, params={"word": "观察"}).is_success
    assert "观察" not in client.get(words, headers=admin).json()


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_friendship_transitions_and_ownership(community, action):
    client = community
    path = "/api/friends"

    def relationship(uid, other):
        return client.get(f"/api/players/{other}", headers=headers(uid)).json()["relationship"]

    assert relationship(2, 2) == "self"
    assert relationship(2, 3) == "none"
    for other, expected in [(2, 422), (1, 404), (999, 404)]:
        assert client.post(path, headers=headers(2), json={"user_id": other}).status_code == expected
    reply = client.post(path, headers=headers(2), json={"user_id": 3})
    assert reply.status_code == 201
    decision = f"{path}/{reply.json()['id']}"
    assert relationship(2, 3) == "outgoing" and relationship(3, 2) == "incoming"
    assert client.post(path, headers=headers(3), json={"user_id": 2}).status_code == 409
    assert client.put(decision, headers=headers(2), json={"action": action}).status_code == 403
    assert client.delete(decision, headers=headers(4)).status_code == 404
    assert client.put(decision, headers=headers(3), json={"action": action}).is_success
    assert client.put(decision, headers=headers(3), json={"action": action}).status_code == 403
    if action == "accept":
        assert relationship(3, 2) == "accepted"
        assert client.get(path, headers=headers(2)).json()[0]["other_id"] == 3
        assert client.delete(decision, headers=headers(2)).is_success
    assert relationship(3, 2) == "none"


def test_only_one_concurrent_friend_decision_can_succeed(community):
    created = community.post("/api/friends", headers=headers(2), json={"user_id": 3})
    path = f"/api/friends/{created.json()['id']}"
    start = Barrier(2)

    def decide(action):
        start.wait(timeout=10)
        return action, community.put(path, headers=headers(3), json={"action": action}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = dict(pool.map(decide, ("accept", "reject")))
    assert sorted(outcomes.values()) == [200, 403]
    friends = community.get("/api/friends", headers=headers(2)).json()
    assert bool(friends) == (outcomes["accept"] == 200)
