"""Isolated stream, mutation, account and conversation regression checks."""
import io
import json
import os
import tempfile
import urllib.request
from unittest.mock import patch

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(ATLAS_DATA=folder, ATLAS_MVP_ROOT=folder, GEMINI_MODEL="",
                      DEEPSEEK_MODEL="fixture", DEEPSEEK_API_KEY="fixture")
    from atlas.ai import settings as ai_settings
    from atlas.workbench import threads as workbench_threads
    from scripts.seed import app, seed
    seed()
    alice, bob = TestClient(app), TestClient(app)
    for client, name in [(alice, "alice"), (bob, "bob")]:
        assert client.post("/api/auth/login", json={"username":name, "password":"Alice123!" if name=="alice" else "Bob12345!"}).is_success

    class Stream(io.BytesIO):
        headers = {"Content-Type":"text/event-stream"}

    def chat(tid, rid, complete=True):
        body = b"".join(b"data: " + json.dumps({"choices":[{"delta":{"content":ch}}]}).encode() + b"\n\n"
                        for ch in "你好")
        with patch.object(urllib.request.OpenerDirector, "open",
                          return_value=Stream(body + (b"data: [DONE]\n\n" if complete else b""))):
            response = alice.post("/api/pack/chat-stream", json={"thread_id":tid,"request_id":rid,"value":"测试"})
            return [json.loads(line) for line in response.text.splitlines()]

    url = "/api/pack/threads"
    assert alice.post(url,json={"active":"main","op":"new"}).json()["id"] == "main"
    assert len(alice.get(url).json()) == 1
    assert chat("main","cut",False)[-1].get("error")
    assert not alice.get("/api/pack").json()["messages"]
    assert chat("main","first") == [{"delta":"你"},{"delta":"好"},{"done":True}]
    assert chat("main","first") == [{"done":True}]
    assert alice.post(url,json={"active":"main","op":"rename","title":"我的测试"}).is_success
    other = alice.post(url,json={"active":"main","op":"new"}).json()["id"]
    assert alice.post(url,json={"active":other,"op":"new"}).json()["id"] == other
    assert not alice.get("/api/pack").json()["messages"]
    assert chat("main","stale")[-1].get("error")
    assert bob.post(url,json={"active":"main","op":"switch","target":other}).status_code == 404
    assert len(bob.get(url).json()) == 1
    assert alice.post("/api/pack/action",json={"op":"lock","value":"sodium"}).is_success
    assert alice.post(url,json={"active":other,"op":"switch","target":"main"}).is_success
    pack = alice.get("/api/pack").json()
    assert pack["messages"] == [["测试","你好"]] and "sodium" in pack["locks"]
    assert alice.get(url).json()[0]["title"] == "我的测试"
    # Reuse an existing blank when a player returns to an older thread first.
    assert alice.post(url,json={"active":"main","op":"new"}).json()["id"] == other
    assert alice.post(url,json={"active":other,"op":"switch","target":"main"}).is_success
    assert alice.post(url,json={"active":"main","op":"delete"}).is_success
    assert len(alice.get(url).json()) == 1
    assert not alice.get("/api/pack").json()["messages"]

    # Delete non-current, mixed and all threads by ID. Duplicate titles and
    # filtered lists cannot be mistaken for positions in the original list.
    def batch(active, *ids):
        return alice.post(url, json={"op":"delete", "active":active, "targets":ids})

    def new(active):
        return alice.post(url, json={"op":"new", "active":active}).json()["id"]

    preview = alice.post("/api/pack/action", json={"op":"preview_add", "value":"jei", "thread_id":other,
                         "request_id":"test-preview", "context":{"page":{"name":"library"},"online":False,
                         "reference":{"kind":"mod","slug":"jei","title":"JEI"}}})
    assert preview.is_success, preview.text[:200]
    token = preview.json()["messages"][-1][4]["plan"]["id"]
    middle = new(other)
    assert chat(middle, "second")[-1] == {"done":True}
    next_one = new(middle)
    assert chat(next_one, "between")[-1] == {"done":True}
    active = new(next_one)
    assert chat(active, "third")[-1] == {"done":True}
    assert "error" in chat(active, "test-preview")[-1]
    summary = {"thread_id":"main","request_id":"topic"}
    with patch.object(ai_settings, "request_message", return_value={"content":"使用 JEI 可以看配方。"}):
        response = bob.post("/api/pack/chat-stream", json={**summary, "value":"请问怎么看物品合成配方？",
                            "context":{"page":{"name":"bench"}}})
        assert json.loads(response.text.splitlines()[-1]) == {"done":True}
    foreign = bob.post(url,json={"active":"main","op":"new"}).json()["id"]
    with patch.object(ai_settings, "request_chat", return_value="JEI 合成配方") as model:
        for _ in range(2):
            assert bob.post(url+"/summary",json=summary).json()["title"] == "JEI 合成配方"
        assert model.call_count == 1
        assert bob.get(url).json()[1]["title"] == "JEI 合成配方"
        assert bob.post(url+"/summary",json={**summary,"request_id":"other"}).json()["title"] is None
        assert alice.post(url+"/summary",json=summary).status_code == 404
    assert bob.post(url,json={"active":foreign,"op":"switch","target":"main"}).is_success
    assert bob.post(url,json={"active":"main","op":"rename","title":"手动标题"}).is_success
    assert bob.post(url+"/summary",json=summary).json()["title"] == "手动标题"
    assert bob.post(url,json={"active":"main","op":"new"}).json()["id"] == foreign
    assert bob.post(url,json={"active":foreign,"op":"new"}).json()["id"] == foreign
    before = alice.get(url).json()
    state = alice.get("/api/pack").json()
    assert batch(active).status_code == 422
    assert batch(middle,other).status_code == 409
    assert batch(active,other,foreign,active).status_code == 404
    assert before == alice.get(url).json() and state == alice.get("/api/pack").json()
    assert len(bob.get(url).json()) == 2
    with app.state.db.connect() as c:
        assert c.execute("SELECT 1 FROM assistant_plans WHERE id=?", (token,)).fetchone()
        assert c.execute("SELECT typeof(value) FROM pack_requests WHERE request_id='first'").fetchone()[0] == "blob"
        c.execute("UPDATE pack_requests SET value='测试' WHERE request_id='third'")
        workbench_threads.migrate_chat_requests(c)
        workbench_threads.migrate_chat_requests(c)
        assert c.execute("SELECT value FROM pack_requests WHERE request_id='test-preview'").fetchone()[0] == "jei"
    assert chat(active, "third") == [{"done":True}]
    assert batch(active,other,next_one,next_one).json()["id"] == active
    assert [x["id"] for x in alice.get(url).json()] == [active,middle]
    assert state == alice.get("/api/pack").json()
    with app.state.db.connect() as c:
        assert not c.execute("SELECT 1 FROM assistant_plans WHERE id=?", (token,)).fetchone()
    assert alice.post("/api/assistant/decision",json={"id":token,"action":"apply"}).status_code == 409
    new_one = new(active)
    assert batch(new_one,active,new_one).json()["id"] == middle
    assert alice.get("/api/pack").json()["messages"] == [["测试","你好"]]
    last = new(middle)
    empty = batch(last,middle,last).json()["id"]
    assert empty not in {last,middle}
    assert alice.get(url).json() == [{"id":empty,"title":"新对话"}]
    state = alice.get("/api/pack").json()
    assert not state["messages"] and state["locks"] == ["sodium"] and "jei" not in state["mods"]
    print("PASS streaming, retry, active and archived batch deletion, preview cleanup, stale requests and account isolation.")
