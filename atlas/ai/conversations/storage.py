"""Account-scoped conversation storage.

One message row is a completed question/answer pair. A turn and its visible
tool trace commit together. Raw selections, temporary tokens, request bodies
and image bytes never enter the attachment table. The caller owns transactions.
"""
import hashlib
import json
import re
import secrets
import time

from fastapi import HTTPException

from backend.database.migrations import schema

from . import memory

CONTEXT_TURNS = memory.HISTORY_TURNS
_INTERNAL_FIELDS = ("_pools", "_memory")
CONTEXT_FIELDS = ("recommendations", "recommendation", "search_terms", "search_notice", *_INTERNAL_FIELDS)
CHAT_FIELDS = frozenset((*CONTEXT_FIELDS, "thread_id", "thread_title", "messages"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_conversations(
    uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tid TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0,1)),
    revision INTEGER NOT NULL DEFAULT 0,
    touched INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '新对话',
    manual_title TEXT,
    summary TEXT,
    context TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(uid,tid)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_conversation ON ai_conversations(uid) WHERE active=1;
CREATE TABLE IF NOT EXISTS ai_messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid INTEGER NOT NULL,
    tid TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    kind TEXT,
    metadata TEXT,
    created_at INTEGER NOT NULL,
    FOREIGN KEY(uid,tid) REFERENCES ai_conversations(uid,tid) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS messages_by_thread ON ai_messages(uid,tid,id);
CREATE INDEX IF NOT EXISTS message_plan ON ai_messages(uid,tid,json_extract(metadata,'$.plan.id'));
CREATE TABLE IF NOT EXISTS ai_tool_calls(
    message_id INTEGER NOT NULL REFERENCES ai_messages(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    step TEXT NOT NULL,
    PRIMARY KEY(message_id,position)
);
CREATE TABLE IF NOT EXISTS ai_attachments(
    message_id INTEGER PRIMARY KEY REFERENCES ai_messages(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    slug TEXT
);
"""


def initialize(c):
    schema(c, "conversations", 1, SCHEMA)


def chat_digest(prompt):
    # Idempotent retries need equality only. Store bytes to distinguish the
    # fingerprint from legacy text, including prompts that look like hashes.
    return hashlib.sha256(prompt.encode()).digest()


def greeting(text):
    return bool(re.fullmatch(r"(?:你好|您好|嗨|在吗|hello|hi|hey)[!！?？。~～\s]*", text.strip(), re.I))


def title(s):
    if s.get("thread_title"):
        return s["thread_title"]
    messages = s.get("messages") or []
    if not messages:
        return "新对话"
    turn = next((m for m in messages if not greeting(m[0])), messages[0])
    query = " ".join(turn[0].split())
    if greeting(query):
        return "日常问候"
    meta = turn[4] if len(turn) > 4 else {}
    label = (meta.get("reference") or {}).get("label", "")
    if meta.get("jvm"):
        return "JVM 启动参数建议"
    if meta.get("post"):
        return "动态草稿润色"
    if label and meta["reference"]["kind"] in ("mod", "shader"):
        return (label + (" · 草稿调整" if meta.get("plan") else " · 项目介绍"))[:28]
    query = re.sub(r"^(?:(?:请问|请|帮我|能否|可以|麻烦你|我想|给我)\s*)+", "", query) or query
    return re.split(r"[。？！!?\n]", query, maxsplit=1)[0].strip()[:26] or "工坊讨论"


def active_id(c, uid):
    row = c.execute("SELECT tid FROM ai_conversations WHERE uid=? AND active=1", (uid,)).fetchone()
    return row[0] if row else "main"


def _ensure_main(c, uid):
    if not c.execute("SELECT 1 FROM ai_conversations WHERE uid=? AND active=1", (uid,)).fetchone():
        c.execute("INSERT INTO ai_conversations(uid,tid,touched,active) VALUES(?,'main',?,1)",
                  (uid, time.time_ns()))


def list_threads(c, uid):
    rows = c.execute("""SELECT tid,coalesce(manual_title,summary,title) FROM ai_conversations
                        WHERE uid=? ORDER BY active DESC,touched DESC""", (uid,))
    return [{"id": tid, "title": name} for tid, name in rows] or [{"id": "main", "title": "新对话"}]


def reserve_summary(c, uid, tid, fallback):
    changed = c.execute("""UPDATE ai_conversations SET summary=?
                           WHERE uid=? AND tid=? AND summary IS NULL""", (fallback, uid, tid))
    if changed.rowcount:
        return None
    return c.execute("SELECT summary FROM ai_conversations WHERE uid=? AND tid=?", (uid, tid)).fetchone()[0]


def complete_summary(c, uid, tid, fallback, name):
    changed = c.execute("""UPDATE ai_conversations SET summary=?
                           WHERE uid=? AND tid=? AND manual_title IS NULL AND summary=?""",
                        (name, uid, tid, fallback))
    return name if changed.rowcount else None


def messages_page(c, uid, tid, *, before=None, limit=30):
    """Newest page first, oldest turn first within a page, with an exclusive cursor."""
    if not c.execute("SELECT 1 FROM ai_conversations WHERE uid=? AND tid=?", (uid, tid)).fetchone():
        if tid != "main" or c.execute("SELECT 1 FROM ai_conversations WHERE uid=?", (uid,)).fetchone():
            raise HTTPException(404, "会话已删除")
    return _page(c, uid, tid, before, limit)


def _page(c, uid, tid, before, limit):
    # Fetch only the requested turns. A long-running conversation must not make
    # opening the workbench or requesting a model context scan its whole trace.
    boundary = "" if before is None else " AND m.id<?"
    params = (uid, tid) if before is None else (uid, tid, before)
    rows = c.execute("""
        SELECT m.id,m.question,m.answer,m.kind,m.metadata,a.kind,a.label,a.slug,m.created_at FROM ai_messages m
        LEFT JOIN ai_attachments a ON a.message_id=m.id WHERE m.uid=? AND m.tid=?"""
        + boundary + " ORDER BY m.id DESC LIMIT ?", (*params, limit + 1)).fetchall()
    next_before = rows[limit - 1][0] if len(rows) > limit else None
    rows = rows[:limit]
    steps = {}
    if rows:
        placeholders = ",".join("?" for _ in rows)
        for message_id, step in c.execute(
            f"SELECT message_id,step FROM ai_tool_calls WHERE message_id IN ({placeholders}) ORDER BY message_id,position",
            tuple(row[0] for row in rows),
        ):
            steps.setdefault(message_id, []).append(json.loads(step))
    items = []
    for mid, question, answer, kind, metadata, ref, label, slug, created_at in reversed(rows):
        turn = [question, answer]
        if kind:
            turn.append(kind)
        if mid in steps or metadata:
            turn.append(steps.get(mid, []))
        if metadata:
            meta = json.loads(metadata)
            if ref:
                meta["reference"] = {"kind": ref, "label": label}
                if slug:
                    meta["reference"]["slug"] = slug
            turn.append(meta)
        items.append({"id": mid, "created_at": created_at, "message": turn})
    return {"thread_id": tid, "items": items, "next_before": next_before}


def load(c, uid, tid=None, *, internal=False):
    """Build the wire-compatible view and return a separate optimistic version."""
    if tid is None:
        tid = active_id(c, uid)
    row = c.execute("SELECT context,manual_title,revision FROM ai_conversations WHERE uid=? AND tid=?",
                    (uid, tid)).fetchone()
    if not row:
        if tid == "main" and not c.execute("SELECT 1 FROM ai_conversations WHERE uid=?", (uid,)).fetchone():
            return {"messages": [], "thread_id": tid}, 0
        raise HTTPException(404, "会话已删除")
    state = json.loads(row[0])
    if not internal:
        for key in _INTERNAL_FIELDS:
            state.pop(key, None)
    window = _page(c, uid, tid, None, CONTEXT_TURNS)
    state.update(thread_id=tid, messages=[row["message"] for row in window["items"]])
    if row[1]:
        state["thread_title"] = row[1]
    return state, row[2]


def check_version(c, uid, tid, revision):
    _ensure_main(c, uid)
    if not c.execute("""SELECT 1 FROM ai_conversations
                        WHERE uid=? AND tid=? AND active=1 AND revision=?""", (uid, tid, revision)).fetchone():
        raise HTTPException(409, "对话已切换或内容已更新，请刷新重试")


def append(c, uid, state, revision):
    tid = state["thread_id"]
    check_version(c, uid, tid, revision)
    memory.remember(state)
    context = {key: state[key] for key in CONTEXT_FIELDS if key in state}
    c.execute("""UPDATE ai_conversations SET context=?,title=?,revision=revision+1,touched=?
                 WHERE uid=? AND tid=?""", (json.dumps(context), title(state), time.time_ns(), uid, tid))
    turn = state["messages"][-1]
    meta = dict(turn[4]) if len(turn) > 4 else None
    ref = meta.pop("reference", None) if meta else None
    mid = c.execute("""INSERT INTO ai_messages(uid,tid,question,answer,kind,metadata,created_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (uid, tid, turn[0], turn[1], turn[2] if len(turn) > 2 else None,
                     json.dumps(meta) if meta is not None else None, time.time_ns() // 1_000_000)).lastrowid
    if ref:
        c.execute("INSERT INTO ai_attachments VALUES(?,?,?,?)", (mid, ref["kind"], ref["label"], ref.get("slug")))
    if len(turn) > 3:
        c.executemany("INSERT INTO ai_tool_calls VALUES(?,?,?)",
                      ((mid, n, json.dumps(step)) for n, step in enumerate(turn[3])))


def decision_metadata(c, uid, tid, plan_id):
    # A pending preview may outlive the ten-turn model context.
    row = c.execute("""SELECT metadata FROM ai_messages WHERE uid=? AND tid=?
                       AND json_extract(metadata,'$.plan.id')=?""", (uid, tid, plan_id)).fetchone()
    return json.loads(row[0]) if row else None


def update_decision(c, uid, tid, meta, answer):
    updated = c.execute("""UPDATE ai_messages SET answer=?,metadata=? WHERE uid=? AND tid=?
                           AND json_extract(metadata,'$.plan.id')=?""",
                        (answer, json.dumps(meta), uid, tid, meta["plan"]["id"]))
    if updated.rowcount != 1:
        raise HTTPException(409, "该预览已失效，请重新生成")
    c.execute("UPDATE ai_conversations SET revision=revision+1 WHERE uid=? AND tid=?", (uid, tid))


def change(c, uid, command):
    _ensure_main(c, uid)
    active = active_id(c, uid)
    if active != command.active:
        raise HTTPException(409, "另一页面已切换对话，请刷新。")
    if command.op == "rename":
        name = command.title.strip()
        if not name:
            raise HTTPException(422, "请输入对话名称")
        c.execute("UPDATE ai_conversations SET manual_title=?,summary=NULL WHERE uid=? AND tid=?",
                  (name, uid, active))
        return active
    if command.op == "delete":
        targets = set(command.targets) if "targets" in command.model_fields_set else {command.target or active}
        if not targets:
            raise HTTPException(422, "请先勾选要删除的会话。")
        deleted = c.executemany("DELETE FROM ai_conversations WHERE uid=? AND tid=?",
                                ((uid, tid) for tid in targets))
        if deleted.rowcount != len(targets):
            raise HTTPException(404, "会话列表已变化，请重新选择。")
        c.executemany("DELETE FROM assistant_plans WHERE uid=? AND tid=?", ((uid, tid) for tid in targets))
        if active not in targets:
            return active
        selected = c.execute("SELECT tid FROM ai_conversations WHERE uid=? ORDER BY touched DESC LIMIT 1",
                             (uid,)).fetchone()
    elif command.op == "switch":
        selected = c.execute("SELECT tid FROM ai_conversations WHERE uid=? AND tid=?",
                             (uid, command.target)).fetchone()
        if not selected:
            raise HTTPException(404, "未找到该对话")
    else:
        # An empty thread can be reused, even after switching to a different one.
        selected = c.execute("""SELECT tid FROM ai_conversations a WHERE uid=? AND NOT EXISTS
                                (SELECT 1 FROM ai_messages m WHERE m.uid=a.uid AND m.tid=a.tid)
                                ORDER BY active DESC,touched DESC LIMIT 1""", (uid,)).fetchone()
    if selected and selected[0] == active:
        return active
    c.execute("UPDATE ai_conversations SET active=0,touched=? WHERE uid=? AND active=1", (time.time_ns(), uid))
    if selected:
        c.execute("UPDATE ai_conversations SET active=1 WHERE uid=? AND tid=?", (uid, selected[0]))
        return selected[0]
    tid = secrets.token_hex(12)
    c.execute("INSERT INTO ai_conversations(uid,tid,touched,active) VALUES(?,?,?,1)", (uid, tid, time.time_ns()))
    return tid
