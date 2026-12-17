"""Exercise independent chat and pack writes with a stalled fake model."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient


def verify():
    from atlas.ai import settings as ai_settings
    from atlas.gateway.device import DeviceContext
    from atlas.packs import service as pack_service
    from atlas.workbench import threads as workbench_threads
    from scripts.seed import app, seed

    seed()
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success
    with app.state.db.connect() as c:
        uid = c.execute("SELECT id FROM users WHERE username='alice'").fetchone()[0]
        initial = pack_service.load_draft(c, uid)
        assert not ({"messages", "thread_id", "thread_title", "recommendations"} & initial.keys())

    def stream(rid):
        return client.post("/api/pack/chat-stream", json={
            "request_id": rid, "thread_id": "main", "value": "测试对话",
            "context": {"page": {"name": "bench"}, "online": False},
        })

    started = Event()
    finish = Event()

    def wait_model(*args, **kwargs):
        started.set()
        assert finish.wait(timeout=15)
        return {"content": "回复完成"}

    with ThreadPoolExecutor(max_workers=1) as pool, patch.object(ai_settings, "request_message", wait_model), \
            patch.object(workbench_threads, "MAX_WORKERS_PER_ACCOUNT", 1), \
            patch.object(workbench_threads, "STREAM_HEARTBEAT_SECONDS", 0.1):
        future = pool.submit(stream, "waiting")
        try:
            assert started.wait(timeout=10)
            assert not finish.wait(0.5)
            assert stream("overload").status_code == 429
            assert client.post("/api/pack/action", json={"op": "lock", "value": "sodium"}).is_success
            assert client.post("/api/pack/threads", json={
                "op": "rename", "active": "main", "title": "边聊天边编辑",
            }).is_success
        finally:
            finish.set()
        events = [json.loads(line) for line in future.result().text.splitlines()]
        assert events[-1] == {"done": True} and any("waiting_seconds" in event for event in events)

    state = client.get("/api/pack").json()
    assert state["messages"][-1][:2] == ["测试对话", "回复完成"]
    assert "waiting_seconds" not in str(state["messages"])
    assert state["locks"] == ["sodium"] and state["thread_title"] == "边聊天边编辑"
    with app.state.db.connect() as c:
        after_edit = pack_service.load_draft(c, uid)
        assert after_edit["locks"] == ["sodium"] and "messages" not in after_edit
        assert c.execute("SELECT COUNT(*) FROM ai_messages WHERE uid=?", (uid,)).fetchone()[0] == 1

    # The device bridge is available during this request only; the model sees
    # scoped evidence, and the conversation stores just the display reference.
    device = {"uid": uid, "log": {"lines": 1, "sha256": "123456789abc", "evidence": {
        "path": "", "selected_lines": [{"n": 2, "text": "private-test-evidence"}],
    }}}
    token = "b" * 48
    with patch.object(app.state, "device_context", DeviceContext(), create=True), \
            patch.object(ai_settings, "request_message", return_value={"content": "已分析"}) as model:
        result = client.post("/api/pack/chat-stream", json={
            "request_id": "log", "thread_id": "main", "value": "分析选中行",
            "context": {"page": {"name": "launch"}, "device": device, "reference": {"kind": "log", "token": token}},
        })
        assert json.loads(result.text.splitlines()[-1]) == {"done": True}
        request = model.call_args.args[1]["messages"][1]["content"]
        assert "private-test-evidence" in request and token not in request and '"device"' not in request
    history = client.get("/api/pack").text
    assert "private-test-evidence" not in history and token not in history

    # A preview saves the visible provenance and trace, never its raw selection.
    preview = client.post("/api/pack/action", json={
        "op": "preview_add", "thread_id": "main", "value": "jei", "request_id": "preview",
        "context": {"page": {"name": "library"}, "online": False,
                    "reference": {"kind": "mod", "slug": "jei", "title": "JEI", "body": "private-test-body"}},
    })
    assert preview.is_success, preview.text[:160]
    plan_id = preview.json()["messages"][-1][4]["plan"]["id"]
    with app.state.db.connect() as c:
        assert pack_service.load_draft(c, uid) == after_edit
        assert c.execute("SELECT count(*) FROM ai_tool_calls").fetchone()[0] > 0
        assert c.execute("SELECT count(*) FROM ai_attachments WHERE kind='mod'").fetchone()[0] == 1
        assert not any("private-test-body" in str(tuple(row)) for row in c.execute("SELECT * FROM ai_messages"))
    assert client.post("/api/pack/action", json={"op": "unlock", "value": "sodium"}).is_success
    assert client.post("/api/assistant/decision", json={"id": plan_id, "action": "apply"}).status_code == 409

    # The visible/model context is bounded. The persisted archive remains
    # pageable, with an exclusive cursor that is stable during new replies.
    history_url = "/api/pack/threads/main/messages"
    with patch.object(ai_settings, "request_message", return_value={"content": "普通回复"}) as model:
        for i in range(12):
            assert json.loads(stream("history-" + str(i)).text.splitlines()[-1]) == {"done": True}
        model_history = json.loads(model.call_args.args[1]["messages"][1]["content"])["history"]
        assert len(model_history) == 10
        window = client.get("/api/pack").json()["messages"]
        assert len(window) == 10 and window[0][4]["turn"] == "history-2"
        page = client.get(history_url, params={"limit": 6}).json()
        assert len(page["items"]) == 6 and page["thread_id"] == "main"
        assert [item["message"] for item in page["items"]] == window[-6:]
        assert json.loads(stream("after-first-page").text.splitlines()[-1]) == {"done": True}
    all_items = page["items"]
    while page["next_before"] is not None:
        assert page["next_before"] == page["items"][0]["id"]
        page = client.get(history_url, params={"before": page["next_before"], "limit": 6}).json()
        all_items = page["items"] + all_items
    ids = [item["id"] for item in all_items]
    assert len(ids) == 15 and ids == sorted(set(ids))
    assert all_items[0]["message"][4]["turn"] == "waiting"
    assert all_items[1]["message"][4]["reference"]["kind"] == "log"
    assert all_items[2]["message"][4]["plan"]["id"] == plan_id
    assert client.post("/api/assistant/decision", json={"id": plan_id, "action": "discard"}).is_success
    assert client.get(history_url).json()["items"][2]["message"][4]["plan"]["state"] == "discarded"
    assert client.get(history_url, params={"limit": 101}).status_code == 422
    assert client.get(history_url, params={"before": 0}).status_code == 422
    bob = TestClient(app)
    assert bob.post("/api/auth/login", json={"username": "bob", "password": "Bob12345!"}).is_success
    assert bob.get(history_url, params={"before": ids[-1]}).json()["items"] == []
    other = client.post("/api/pack/threads", json={"op": "new", "active": "main"}).json()["id"]
    assert bob.get(f"/api/pack/threads/{other}/messages").status_code == 404
    assert client.post("/api/pack/threads", json={"op": "switch", "active": other, "target": "main"}).is_success

    # A late model response must never resurrect a deleted conversation.
    finish.clear()
    started.clear()
    with ThreadPoolExecutor(max_workers=1) as pool, patch.object(ai_settings, "request_message", wait_model):
        future = pool.submit(stream, "deleted")
        try:
            assert started.wait(timeout=10)
            assert client.post("/api/pack/threads", json={"op": "delete", "active": "main"}).is_success
        finally:
            finish.set()
        assert "error" in json.loads(future.result().text.splitlines()[-1])
    assert client.get(history_url).status_code == 404
    with app.state.db.connect() as c:
        for table in ("ai_messages", "ai_tool_calls", "ai_attachments", "assistant_plans"):
            assert not c.execute(f"SELECT 1 FROM {table}").fetchone(), table
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        assert not pack_service.load_draft(c, uid)["locks"]

    print("PASS draft/chat isolation, worker limit, device evidence, scoped cursor history, cascades and late response.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        os.environ.update(ATLAS_DATA=folder, ATLAS_MVP_ROOT=folder, GEMINI_MODEL="",
                          DEEPSEEK_MODEL="fixture", DEEPSEEK_API_KEY="fixture")
        verify()
