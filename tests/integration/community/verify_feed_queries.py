"""Compare recommendation pages with a full sort and count actual SQLite reads."""

import json
import os
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.auth.security import can_view_post, now


def seed(con, viewer):
    """Mix both friendship directions, former interactions and private posts."""
    stamp = now()
    authors = [viewer]
    for index in range(4):
        authors.append(con.execute(
            "INSERT INTO users(username,nickname,password,created_at,last_active) VALUES(?,?,?,?,?)",
            (f"author{index}", f"Author {index}", "", stamp, stamp)).lastrowid)
    for pair in [(viewer, authors[1]), (authors[2], viewer)]:
        con.execute("INSERT INTO friends(requester,receiver,status,created_at) VALUES(?,?,'accepted',?)", (*pair, stamp))
    contacts = set(authors[1:3])
    history = []
    for n in range(420):
        author = authors[n % len(authors)]
        visibility = ("public", "friends", "private")[n % 3]
        hidden = n % 13 == 0
        pid = con.execute(
            "INSERT INTO posts(user_id,content,visibility,hidden,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (author, str(n), visibility, hidden, stamp, stamp)).lastrowid
        names = [f"tag{n % 29}", f"group{n % 11}"]
        con.executemany("INSERT INTO tags VALUES(?,?)", [(pid, name) for name in names])
        viewed, comments, score = n % 2 == 0, n % 7 == 0, 1 + n % 5 if n % 4 == 0 else 0
        if viewed:
            con.execute("INSERT INTO post_views VALUES(?,?)", (pid, viewer))
        if comments:
            for _ in range(2):
                con.execute("INSERT INTO comments(post_id,user_id,content,created_at) VALUES(?,?,?,?)",
                            (pid, viewer, "comment", stamp))
        if score:
            con.execute("INSERT INTO ratings VALUES(?,?,?)", (pid, viewer, score))
        con.execute("INSERT INTO links VALUES(?,?,?)", (pid, "sodium", 12))
        if n % 2:
            con.execute("INSERT INTO post_markers(pid,sec,slug,label) VALUES(?,?,?,?)",
                        (pid, 9, "fabric-api", "test"))
        con.execute("INSERT INTO media(user_id,post_id,filename,kind,mime,size,created_at) VALUES(?,?,?,?,?,?,?)",
                    (author, pid, f"{pid}.png", "image", "image/png", 1, stamp))
        for revision in (1, 2):
            bundle = {"mods": ["sodium"], "shaders": ["sky"], "pack_tags": ["探索"]} if n % 2 else {}
            con.execute("INSERT INTO pack_versions(pid,rev,digest,pins,stamp,bundle,version_name) VALUES(?,?,?,?,?,?,?)",
                        (pid, revision, "test", '{"sodium":{}}', stamp, json.dumps(bundle), str(revision)))
        history.append((dict(id=pid, user_id=author, hidden=hidden, visibility=visibility),
                        names, viewed, comments, score))
    return contacts, history[::-1]


def reference(history, user, contacts):
    visible, authors, tags = [], Counter(), Counter()
    for row, names, viewed, comments, score in history:
        author = row["user_id"]
        if not can_view_post(row, user, author in contacts):
            continue
        visible.append((row, names, viewed))
        if author != user["id"]:
            weight = int(viewed) + 2 * int(comments) + 2 * ((score or 3) - 3)
            authors[author] += weight
            for name in names:
                tags[name] += weight

    def order(item):
        index, (row, names, viewed) = item
        weight = authors[row["user_id"]] + sum(tags[name] for name in names) - 3 * int(viewed)
        return index - 3 * max(-8, min(8, weight))

    return [row["id"] for _, (row, _, _) in sorted(enumerate(visible), key=order)]


def verify(root):
    from atlas.server import app

    db = app.state.db
    assert Path(db.path).resolve().is_relative_to(root)
    client = TestClient(app)
    account = dict(username="reader", password="TemporaryTest123")
    uid = client.post("/api/auth/register", json={**account, "nickname": "reader"}).json()["id"]
    assert client.post("/api/auth/login", json=account).is_success
    with db.connect() as con:
        contacts, history = seed(con, uid)
    connect = db.connect
    queries = []

    @contextmanager
    def traced():
        with connect() as con:
            con.set_trace_callback(queries.append)
            yield con

    def page(**params):
        queries.clear()
        with patch.object(db, "connect", traced):
            response = client.get("/api/posts", params={"category": "recommended", **params})
        assert response.is_success, response.status_code
        reads = [q for q in queries if q.lstrip().startswith(("WITH", "SELECT"))]
        assert all(q.strip() != "SELECT slug,data FROM resources" for q in reads)
        data = response.json()
        for row in data["items"]:
            n = int(row["content"])
            assert row["tags"] == [f"group{n % 11}", f"tag{n % 29}"]
            assert row["views"] == int(n % 2 == 0) and row["comment_count"] == (2 if n % 7 == 0 else 0)
            assert row["my_rating"] == (1 + n % 5 if n % 4 == 0 else 0)
            assert row["rating_avg"] == row["my_rating"] and row["rating_count"] == int(n % 4 == 0)
            assert row["media"][0]["url"] == f"/api/media/{row['media'][0]['id']}"
            assert row["pack"]["revision"] == 2 and row["pack"]["count"] == 1
            assert row["pack"]["shader_count"] == n % 2
            assert row["pack"]["pack_tags"] == (["探索"] if n % 2 else [])
            assert row["mod_slug"] == ("fabric-api" if n % 2 else "sodium")
        return [row["id"] for row in data["items"]], len(reads), data

    expected = reference(history, dict(id=uid, role="user"), contacts)
    costs = []
    for size in (1, 12, 50):
        ids, cost, data = page(page_size=size)
        assert ids == expected[:size] and data["total"] == len(expected)
        costs.append(cost)
    assert len(set(costs)) == 1 and costs[0] <= 17, costs
    result = []
    for index in range(0, len(expected), 23):
        result.extend(page(page_size=23, page=index // 23 + 1)[0])
    assert result == expected
    ids, _, data = page(stream=True, page_size=12)
    while data["next_offset"] is not None:
        batch, _, data = page(stream=True, snapshot=data["snapshot"], offset=data["next_offset"], page_size=12)
        ids.extend(batch)
    assert ids == expected
    friends = {row["id"] for row, *_ in history if row["user_id"] in contacts}
    assert page(scope="friends")[2]["total"] == len(set(expected) & friends)
    with db.connect() as con:
        con.execute("UPDATE users SET role='admin' WHERE id=?", (uid,))
    expected = reference(history, dict(id=uid, role="admin"), contacts)
    assert page(page_size=50, page=3)[0] == expected[100:150]
    print(f"PASS 420 mixed posts, exact recommendation order, visibility and stable pages; SQL reads (1/12/50) {costs}")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        os.environ["ATLAS_DATA"] = str(root / "data")
        os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
        verify(root)
