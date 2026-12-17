"""No provider or game files. Exercise the same SQLite boundaries as chat turns."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from atlas.ai.conversations import memory, storage


@pytest.fixture
def db():
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE users(id INTEGER PRIMARY KEY);
            INSERT INTO users VALUES(1),(2);
            CREATE TABLE assistant_plans(uid INTEGER, tid TEXT);
        """)
        storage.initialize(connection)
        yield connection


def test_history_keeps_latest_text_without_mutating_messages():
    messages = [
        [str(i), "答" * 12_000, "assistant", [{"label": "hidden"}], {"turn": "private"}] for i in range(20)
    ]
    state = {"messages": messages}
    result = memory.history(state)
    assert sum(len(q) + len(a) for q, a, _ in result) <= memory.HISTORY_CHARS
    assert result[-1] == ["19", "答" * 1799 + "…", "assistant"]
    assert len(messages[-1][1]) == 12_000
    assert memory.history(state, turns=0) == []
    ranking = memory.history(state, turns=4, answer_limit=1000)
    assert [x[0] for x in ranking] == ["16", "17", "18", "19"]
    assert all(len(x[1]) == 1000 for x in ranking)
    assert len(memory.history({"messages": [["q", "a"]] * 20})) == 10


def test_old_preferences_survive_only_as_known_labels(db):
    for question in ["找几个冷门的太空模组，我电脑比较差 private-text"] + ["继续"] * 12:
        state, revision = storage.load(db, 1, internal=True)
        state["messages"].append([question, "写实 private-answer"])
        storage.append(db, 1, state, revision)
    private, _ = storage.load(db, 1, internal=True)
    assert "private-text" not in str(private)
    assert memory.summary(private) == {
        "recent_topics": ["太空"],
        "past_preferences": {"性能": "轻量", "热度": "小众"},
    }
    assert "_memory" not in storage.load(db, 1)[0]
    assert "_memory" not in str(storage.messages_page(db, 1, "main"))
    assert "_memory" in storage.CHAT_FIELDS
    assert len(storage.messages_page(db, 1, "main")["items"]) == 13


def test_preference_refinement_and_negation():
    prefs = {}
    memory.update_preferences(prefs, "低配，写实，冷门")
    memory.update_preferences(prefs, "热门与冷门有什么区别？")
    assert prefs == {"性能": "轻量", "风格": "写实", "热度": "小众"}
    memory.update_preferences(prefs, "不要写实了，改成热门一点的，画质优先")
    assert prefs == {"性能": "画质", "热度": "热门"}


def test_model_receives_bounded_text_and_hints_only():
    from atlas.ai.conversations.engine import interpret_online
    from atlas.ai.tools.assistant import Assistant, Context

    state = {"messages": [["找几个轻量冒险模组", "答" * 9_000]], "mods": [], "locks": []}
    memory.remember(state)
    memory.visual_context(state, "recommend", ["space"], "黑洞 private")
    context = Context(page={"name": "bench"}, online=False)
    agent = Assistant(context, {}, state, None, None, "继续", None, read_log=None)
    with (
        patch("atlas.ai.tools.assistant.vanilla_wiki.available", return_value=False),
        patch("atlas.ai.settings.request_message", return_value={"content": "好"}) as model,
    ):
        interpret_online("继续", {}, state, None, assistant=agent)
    payload = json.loads(model.call_args.args[1]["messages"][1]["content"])
    assert payload["memory"]["past_preferences"] == {"性能": "轻量"}
    assert len(payload["history"][0][1]) == 1800
    assert "黑洞" not in str(payload) and "private" not in str(payload)


def test_attachment_quoted_text_and_trace_data_never_supply_preferences():
    turn = [
        "高画质和联机",
        "冷门",
        "assistant",
        [{"tool": "inspect_pack", "label": "private"}, {"tool": "untrusted"}],
        {"reference": {"kind": "log", "label": "token"}},
    ]
    state = {"messages": [turn]}
    memory.remember(state)
    assert memory.summary(state) == {"recent_topics": ["草稿检查"]}
    state["messages"].append(["冒险 科技 太空 建筑 生存 魔法 联机", ""])
    memory.remember(state)
    assert len(memory.summary(state)["recent_topics"]) == 6


def test_image_feature_is_private_and_scoped_to_resource_and_thread(db):
    state, revision = storage.load(db, 1, internal=True)
    raw = "black hole · private-observation · data:image/jpeg;base64,private"
    assert memory.visual_context(state, "recommend", ["space"], raw) == raw
    assert memory.visual_context(state, "recommend_shaders", ["sky"], "极光 private") == "极光 private"
    state["messages"].append(["看看相似的", "收到"])
    storage.append(db, 1, state, revision)
    stored = db.execute("SELECT context FROM ai_conversations").fetchone()[0]
    assert json.loads(stored)["_memory"]["visual"] == {"mod": ["黑洞"], "shader": ["极光"]}
    assert "private" not in stored
    assert "_memory" not in storage.load(db, 1)[0]
    assert memory.summary(state) == {}
    assert "_memory" not in storage.load(db, 2, internal=True)[0]

    new = storage.change(db, 1, SimpleNamespace(op="new", active="main"))
    assert "_memory" not in storage.load(db, 1, internal=True)[0]
    storage.change(db, 1, SimpleNamespace(op="switch", active=new, target="main"))
    restored, rev = storage.load(db, 1, internal=True)
    assert "黑洞" in memory.visual_context(restored, "next_batch", ("mod", []), None)
    assert memory.visual_context(restored, "recommend", ["other"], None) is None
    assert memory.visual_context(restored, "next_batch", ("mod", []), None) is None
    assert "极光" in memory.visual_context(restored, "next_batch", ("shader", []), None)
    restored["messages"].append(["改成其他推荐", "收到"])
    storage.append(db, 1, restored, rev)
    with pytest.raises(HTTPException) as err:
        storage.append(db, 1, state, revision)
    assert err.value.status_code == 409
    assert "黑洞" not in str(storage.load(db, 1, internal=True)[0])
    storage.change(db, 1, SimpleNamespace(op="delete", active="main", target="main", model_fields_set=set()))
    assert not db.execute("SELECT 1 FROM ai_conversations WHERE tid='main'").fetchone()
    assert "_memory" not in storage.load(db, 1, internal=True)[0]
