"""Isolated API regression checks for the plaza."""
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend import main


def check(response):
    assert response.is_success, response.text
    return response.json()


with TemporaryDirectory() as folder:
    app = main.create_app(folder)

    def account(name):
        client = TestClient(app)
        data = dict(username=name, password="Test12345!")
        check(client.post("/api/auth/register", json={**data, "nickname": name}))
        check(client.post("/api/auth/login", json=data))
        return client

    a, b, c = map(account, ["reader", "writer", "builder"])

    def publish(client, tag, visibility="public"):
        return check(client.post("/api/posts", json=dict(
            content="plaza " + tag, tags=[tag], visibility=visibility)))["id"]

    def feed(**params):
        return check(a.get("/api/posts", params=params))

    private = publish(b, "rare", "private")
    liked = publish(b, "rare")
    match = publish(c, "rare")
    latest = publish(c, "common")
    path = f"/api/posts/{liked}/view"
    assert check(b.post(path))["views"] == 0
    assert a.post(f"/api/posts/{private}/view").status_code == 404
    assert feed(category="recommended")["items"][0]["id"] == latest
    for _ in range(2):
        assert check(a.post(path)) == {"views": 1}
    assert check(c.post(path)) == {"views": 2}
    ranked = feed(category="recommended")["items"]
    assert ranked[0]["id"] == match
    assert next(p for p in ranked if p["id"] == liked)["views"] == 2
    assert feed(page=2, page_size=1)["items"][0]["id"] == match
    for _ in range(24):
        publish(c, "common")
    expected = [p["id"] for p in feed(page_size=50)["items"]]
    first = feed(stream=True)
    ids = [p["id"] for p in first["items"]]
    assert ids == expected[:12]
    publish(c, "new")
    check(c.delete(f"/api/posts/{expected[13]}"))
    params = dict(stream=True, snapshot=first["snapshot"], offset=first["next_offset"])
    assert b.get("/api/posts", params=params).status_code == 409
    while params["offset"] is not None:
        batch = feed(**params)
        ids.extend(p["id"] for p in batch["items"])
        params["offset"] = batch["next_offset"]
    assert ids == expected[:13] + expected[14:]
    print("PASS feed ranking, unique views, permissions, paging and stable streaming")
