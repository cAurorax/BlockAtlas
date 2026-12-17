"""Community transactions, role boundaries and media ownership with independent app instances."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from backend.core.contracts import CommunityFeatures
from backend.main import create_app


def ok(response):
    assert response.is_success, (response.request.url.path, response.status_code, response.text[:160])
    return response.json()


def join(client, name):
    account = {"username": name, "password": "IsolatedTest123"}
    ok(client.post("/api/auth/register", json={**account, "nickname": name}))
    return ok(client.post("/api/auth/login", json=account))


def image():
    data = BytesIO()
    Image.new("RGB", (4, 4), (14, 98, 32)).save(data, "PNG")
    return data.getvalue()


def check_core(root):
    app = create_app(root / "core")
    with TestClient(app) as client, TestClient(app) as viewer:
        user = join(client, "first")
        assert "default_visibility" not in user["user"]
        join(viewer, "second")
        assert client.post("/api/media", files={"file": ("broken.png", b"not an image")}).status_code == 415
        uploaded = ok(client.post("/api/media", files={"file": ("ok.png", image())}))
        assert viewer.get(uploaded["url"]).status_code == 404
        # The bare community uses its browser cookie first. Native media
        # requests without a cookie can still use a token scoped to this URL.
        assert client.get(uploaded["url"], params={"token": "expired"}).content == image()
        assert viewer.get(uploaded["url"], params={"token": user["token"]}).status_code == 404
        with TestClient(app) as native:
            assert native.get(uploaded["url"], params={"token": user["token"]}).content == image()
            assert native.get("/api/auth/me", params={"token": user["token"]}).status_code == 401
        payload = {"content": "attached", "media_ids": [uploaded["id"]], "visibility": "private"}
        assert viewer.post("/api/posts", json=payload).status_code == 403

        # The two requests must never succeed in assigning one upload to two posts.
        barrier = Barrier(2)

        def create(_):
            with TestClient(app, headers={"Authorization": "Bearer " + user["token"]}) as writer:
                barrier.wait(timeout=10)
                return writer.post("/api/posts", json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(create, range(2)))
        assert sorted(r.status_code for r in responses) == [201, 403]
        pid = next(r for r in responses if r.status_code == 201).json()["id"]
        assert viewer.get(uploaded["url"]).status_code == 404
        assert viewer.get(f"/api/posts/{pid}").status_code == 404
        assert not ok(client.get("/api/posts?category=pack"))["items"]
        updated = ok(
            client.put(
                f"/api/posts/{pid}",
                json={
                    **payload,
                    "visibility": "friends",
                    "content": "内容 测试违禁词",
                    "tags": ["测试违禁词", "*****"],
                },
            )
        )
        assert updated["content"] == "内容 *****" and updated["tags"] == ["*****"]
        assert viewer.get(uploaded["url"]).status_code == 404
        ok(client.put(f"/api/posts/{pid}", json={**payload, "visibility": "public"}))
        assert viewer.get(uploaded["url"]).content == image()
        assert ok(viewer.get("/api/posts?start=0001-01-01&end=9999-12-31"))["total"] == 1
        ok(client.delete(f"/api/posts/{pid}"))
        assert viewer.get(uploaded["url"]).status_code == 404
        assert not list(app.state.uploads.iterdir())


def check_hooks(root):
    def reject(con, pid, body):
        assert con.in_transaction
        assert con.execute("SELECT content FROM posts WHERE id=?", (pid,)).fetchone()[0] == body.content
        raise HTTPException(409, "attachment conflict")

    features = CommunityFeatures(
        cookie_name="test_session",
        save_attachment=reject,
        media_query_overrides_cookie=True,
        session_fields=lambda con, uid: {"test_uid": uid},
    )
    app = create_app(root / "extended", features=features)
    with TestClient(app) as client:
        session = join(client, "sample")
        user = session["user"]
        assert user["test_uid"] == user["id"] and client.cookies.get("test_session")
        media = ok(client.post("/api/media", files={"file": ("ok.png", image())}))
        # Block Atlas supports native previews alongside a different browser
        # session. An explicit bearer header always wins over the query.
        expired = {"token": "expired"}
        assert client.get(media["url"], params=expired).status_code == 401
        bearer = {"Authorization": "Bearer " + session["token"]}
        assert client.get(media["url"], params=expired, headers=bearer).content == image()
        with TestClient(app) as other:
            join(other, "native")
            assert other.get(media["url"]).status_code == 404
            assert other.get(media["url"], params={"token": session["token"]}).content == image()
        response = client.post(
            "/api/posts",
            json={
                "content": "rollback",
                "media_ids": [media["id"]],
                "tags": ["test"],
            },
        )
        assert response.status_code == 409 and response.json()["detail"] == "attachment conflict"
        with app.state.db.connect() as con:
            for table in ("posts", "tags"):
                assert not con.execute(f"SELECT 1 FROM {table}").fetchone()
            assert con.execute("SELECT post_id FROM media").fetchone()[0] is None
        ok(client.post("/api/auth/logout"))
        assert client.get("/api/auth/me").status_code == 401


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check_core(Path(folder))
        check_hooks(Path(folder))
    print(
        "PASS core API, independent extension hooks, atomic attachment rollback, concurrent media ownership"
    )
