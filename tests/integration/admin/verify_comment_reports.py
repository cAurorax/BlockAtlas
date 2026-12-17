"""Exercise independent post and comment decisions on an isolated community service."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from atlas.application import create_application
from atlas.core.demo_data import seed_demo
from tests.support.server import ok


def check(path):
    app = create_application(path, mode="cloud")
    seed_demo(app)

    def account(name, password):
        client = TestClient(app, raise_server_exceptions=False)
        ok(client.post("/api/auth/login", json={"username": name, "password": password}))
        return client

    alice = account("alice", "Alice123!")
    bob = account("bob", "Bob12345!")
    carol = account("carol", "Carol123!")
    admin = account("admin", "Admin123!")
    pid = ok(bob.post("/api/posts", json={"content": "discussion"}))["id"]
    base = f"/api/posts/{pid}"

    def add(client, text, parent=None):
        return ok(client.post(base + "/comments", json={"content": text, "parent_id": parent}))["id"]

    def report(client, cid, reason="original"):
        return client.post(f"/api/comments/{cid}/report", json={"reason": reason})

    def cases():
        return [r for r in ok(admin.get("/api/admin/reports")) if r["pid"] == pid]

    def decide(case, action="hide"):
        observed = case["stamp"] + "|" + ok(admin.get(base))["updated_at"]
        return admin.post(
            f"/api/admin/reports/{case['id']}/decision",
            json={"note": "reviewed", "observed": observed, "action": action},
        )

    private = ok(bob.post("/api/posts", json={"content": "private", "visibility": "private"}))["id"]
    secret = ok(bob.post(f"/api/posts/{private}/comments", json={"content": "secret"}))["id"]
    assert report(alice, secret).status_code == 404
    root = add(bob, "floor")
    child = add(carol, "reply", root)
    nested = add(alice, "remaining", child)
    assert report(bob, root).status_code == 403
    assert report(alice, root, "   ").status_code == 422
    assert report(alice, root, "x" * 251).status_code == 422
    assert not ok(report(alice, child))["duplicate"]
    assert ok(report(alice, child, "other"))["duplicate"]
    assert not ok(alice.get(base))["my_report_pending"]
    assert not ok(alice.get(base + "/discussion"))["items"][0]["my_report_pending"]
    assert ok(alice.get(base + f"/discussion?root={root}"))["items"][1]["my_report_pending"]
    assert not ok(bob.get(base + "/comments"))[1]["my_report_pending"]
    case = cases()[0]
    assert case["reason"] == "original" and case["comment_content"] == "reply"
    assert not ok(report(alice, root))["duplicate"]
    assert not ok(alice.post(base + "/report", json={"reason": "post"}))["duplicate"]
    assert ok(alice.get(base))["my_report_pending"] and len(cases()) == 3
    assert not ok(report(bob, child))["duplicate"]
    assert alice.post(f"/api/admin/reports/{case['id']}/close").status_code == 403
    ok(decide(case, "keep"))
    assert not ok(alice.get(base + "/comments"))[1]["my_report_pending"]
    assert not ok(report(alice, child, "again"))["duplicate"]
    assert decide(case).status_code == 409
    case = next(c for c in cases() if c["reason"] == "again")
    with app.state.db.connect() as con:
        con.execute("""CREATE TRIGGER reject_review BEFORE INSERT ON audit_logs
                       WHEN NEW.action='review_decision' BEGIN SELECT RAISE(ABORT,'test'); END""")
    assert decide(case).status_code == 409
    assert ok(alice.get(base))["comment_count"] == 3
    assert ok(alice.get(base + "/comments"))[2]["parent_id"] == child
    with app.state.db.connect() as con:
        con.execute("DROP TRIGGER reject_review")
    ok(decide(case))
    assert all(c["done"] for c in cases() if c["comment_id"] == child)
    assert decide(case).status_code == 409
    assert report(alice, child).status_code == 404
    assert alice.put(f"/api/comments/{child}/like", json={"enabled": True}).status_code == 404
    assert bob.post(base + "/comments", json={"content": "test", "parent_id": child}).status_code == 422
    assert ok(alice.get(base))["comment_count"] == 2
    thread = ok(alice.get(base + "/discussion"))["items"][0]
    assert thread["replies"]["items"][0]["parent_id"] == root
    ok(decide(next(c for c in cases() if c["comment_id"] == root)))
    assert not ok(alice.get(base))["hidden"]
    assert [x["id"] for x in ok(alice.get(base + "/comments"))] == [nested]
    assert ok(alice.get(base + "/discussion"))["items"][0]["parent_id"] is None
    assert sum(not c["done"] for c in cases()) == 1
    with app.state.db.connect() as con:
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
        assert (
            con.execute("SELECT count(*) FROM comments WHERE post_id=? AND hidden=1", (pid,)).fetchone()[0]
            == 2
        )
    reopened = create_application(path, mode="cloud")
    with reopened.state.db.connect() as con:
        assert con.execute("SELECT count(*) FROM reports WHERE pid=?", (pid,)).fetchone()[0] == 4
    print("PASS comment reports, privacy, re-open, stale decisions, rollback, retained replies and restart")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
