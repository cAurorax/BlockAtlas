"""Workbench operations shared by HTTP and chat sessions."""

from copy import deepcopy

from fastapi import FastAPI, HTTPException

from atlas.ai import settings as ai_settings
from atlas.ai.conversations import storage as ai_conversations
from atlas.ai.conversations import turns as chat_turns
from atlas.ai.conversations.edits import SHADER_OPS
from atlas.ai.conversations.engine import interpret_online
from atlas.ai.recommendations.mods import select_mods
from atlas.ai.recommendations.queries import SEARCH_TOOLS, next_request
from atlas.ai.tools import plans as assistant_plans
from atlas.ai.tools.assistant import Assistant
from atlas.packs import service as pack_service
from atlas.packs import shaderpacks
from atlas.packs.drafts import allmods, draft, fail
from atlas.packs.foundation import FABRIC_API
from atlas.packs.rules import complete_dependencies, require_valid
from atlas.resources import shaders
from atlas.resources.providers import resolve_selection
from backend.database.connection import Database

from .models import Action, Resource
from .recommendations import card_sources, recommend, restore_pool, verify_shader_choice


def _undo(s: dict) -> tuple[list, list]:
    if not s["history"]:
        fail("没有可撤销的修改")
    previous = s["history"].pop()
    if isinstance(previous, dict):
        for key in ("origin", "pins"):
            s.pop(key, None)
        previous.pop(
            "messages", None
        )  # Legacy undo records predate independent threads.
        s.update(previous)
        mods, locks = s["mods"], s["locks"]
    else:
        mods, locks = previous
    return mods, locks


def _edit_mods(
    ops: list, cat: dict, mods: list, locks: list, online_notes: dict, changes: list
) -> None:
    for op, k in ops:
        if op in SHADER_OPS:
            continue
        if k == FABRIC_API:
            fail("Fabric API 由游戏自动安装，无需加入草稿")
        if k not in cat or op not in ("lock", "unlock", "remove", "add"):
            fail("未识别资源或操作，草稿未变更")
        if op == "lock" and k not in mods:
            fail("只能锁定包内资源")
        if op == "remove" and k in locks:
            fail(cat[k]["title"] + " 已锁定，请先解锁")
        seq = mods if op in ("add", "remove") else locks
        if op in ("add", "lock") and k not in seq:
            seq.append(k)
            changes.append(
                online_notes[k]
                if op == "add" and k in online_notes
                else {"add": "加入 ", "lock": "锁定 "}[op] + cat[k]["title"]
            )
        elif op == "add" and k in seq and k in online_notes:
            changes.append(cat[k]["title"] + " 已在草稿中")
        if op in ("remove", "unlock") and k in seq:
            seq.remove(k)
            changes.append({"remove": "移除 ", "unlock": "解锁 "}[op] + cat[k]["title"])


def _check_dependencies(
    s: dict, ops: list, cat: dict, mods: list, changes: list
) -> None:
    # Unlocking an old, incompatible pin must remain possible before replacing it.
    if ops and all(op == "unlock" for op, _ in ops):
        return
    if s.get("shaders"):
        iris = shaderpacks.find_iris(cat)
        if ("remove", iris) in ops and iris not in mods:
            fail("光影包仍需要 Iris，请先移除草稿中的光影包")
    added = complete_dependencies(
        mods, cat, removing=(key for op, key in ops if op == "remove")
    )
    changes.extend("补齐依赖 " + dep for dep in added)
    require_valid(cat,mods)


def _append_message(
    s: dict,
    question: str,
    reply: str,
    listed: bool,
    search_trace: list,
    agent: Assistant | None,
    plan,
    b: Action,
) -> None:
    message = [question, reply or s["last"]]
    if listed:
        message.append("recommendations")
    if search_trace:
        if not listed:
            message.append("search")
        message.append(search_trace)
    meta = agent.meta if agent else {}
    if listed:
        meta["sources"] = card_sources(s["recommendations"])
    if agent or listed:
        if len(message) < 3:
            message.append("assistant")
        if len(message) < 4:
            message.append([])
        if agent and isinstance(agent.ref, Resource) and agent.ref.kind == "mod" and not plan:
            meta["reference"]["slug"] = agent.ref.slug
        if b.request_id:
            meta["turn"] = b.request_id
        message.append(meta)
    s["messages"] = (s["messages"] + [message])[-ai_conversations.CONTEXT_TURNS:]


def apply_action(app: FastAPI, db: Database, b: Action, u) -> dict:
    retry_value = (
        ai_conversations.chat_digest(b.value)
        if b.op == "chat" and b.request_id
        else b.value
    )

    def replay(connection):
        if not b.request_id:
            return False
        record = connection.execute(
            "SELECT op,value FROM pack_requests WHERE uid=? AND request_id=?",
            (u["id"], b.request_id),
        ).fetchone()
        if record and tuple(record) != (b.op, retry_value):
            raise HTTPException(409, "此请求编号已用于其他操作")
        return bool(record)

    uid = u["id"]
    is_turn = b.op in ("chat", "recommend", "preview_add")

    def snapshot(c):
        return draft(c, u) | ai_conversations.load(c, uid)[0]

    with db.connect() as c:
        c.execute("BEGIN")
        if replay(c):
            return snapshot(c)
        before_pack = draft(c, u)
        conversation, revision = {}, 0
        if is_turn or b.op == "choose" or b.thread_id is not None:
            conversation, revision = ai_conversations.load(c, uid, internal=True)
        s = deepcopy(before_pack) | conversation
        cat = {**allmods(c), **s.get("pins", {})}
        ops = [(b.op, b.value)]
    if b.thread_id is not None and b.thread_id != s.get("thread_id", "main"):
        raise HTTPException(409, "当前会话已切换，请刷新")
    cfg = agent = plan = None
    # Resolve once per turn so images and chat always use the same account,
    # even when another tab changes the model while a message is in flight.
    if b.op in ("chat", "recommend"):
        cfg = ai_settings.player_config(db, "text", u["id"])
        if not cfg.enabled:
            raise HTTPException(409, "请先在工坊助手中配置并启用模型")
    service = app.state.catalog_service
    if b.context and b.op in ("chat", "preview_add"):
        restore_pool(s)

        device = getattr(app.state, "device_context", None)

        def read_log(token):
            if device is not None:
                return device.log(uid, token, b.context)
            return app.state.log_attachments.read(uid, token)

        def load_launch():
            if device is not None:
                return device.settings(uid, b.context)
            from atlas.launch.settings import load_settings

            with db.connect() as con:
                return load_settings(con, u["id"])

        agent = Assistant(
            b.context,
            cat,
            s,
            service.provider,
            ai_settings.image_config(cfg) if cfg else None,
            b.value,
            load_launch,
            read_log=read_log,
        )
    if b.op == "preview_add":
        if (
            not agent
            or not isinstance(agent.ref, Resource)
            or b.value != agent.ref.slug
        ):
            fail("请先选中 Mod 或光影包")
        ops = [("choose" if agent.ref.kind == "shader" else "add", b.value)]
        agent.progress("预览加入草稿", [b.value], "preview_add")
    if b.op in ("chat", "recommend"):
        direct = agent and b.context.next_batch
        if direct:
            if b.context.wiki or b.context.reference or b.context.page.name == "game":
                fail("请先移除引用或退出专用工具，再换一批。")
            ops, limit = next_request(s.get("_pools", {}), {"kind": direct})
        elif (agent and b.context.online and not b.context.wiki and not b.context.reference
              and b.context.page.name != "game" and s.get("_pools")
              and b.value.strip() in ("换一批", "换一批，保留之前的要求")):
            # Older clients submit the suggestion as plain text.
            ops, limit = next_request(s["_pools"], {})
        else:
            ops, limit = interpret_online(
                b.value, cat, s, cfg, recommend_only=b.op == "recommend", assistant=agent
            )
        if (
            agent
            and not b.context.online
            and any(
                op in SEARCH_TOOLS or op in ("search_add", "add_shader")
                or op in ("choose", "add")
                and value not in cat
                for op, value in ops
            )
        ):
            fail("联网搜索已关闭，请先开启联网后重试。")
    shown_shaders = {item["slug"]: item for item in s.get("recommendations", []) if item.get("kind") == "shader"}
    if sum(op in SHADER_OPS or (op == "choose" and value in shown_shaders) for op, value in ops) > 4:
        fail("每轮最多处理 4 项光影包操作")
    verified_shaders = {}
    pending_cache = []
    original_cat = cat.copy()

    def stage(entries):
        for entry in entries:
            key = entry["slug"]
            if any(x["slug"] == key and x["id"] != entry["id"] for x in pending_cache):
                fail(f"多个组件要求不同的 {key} 版本，无法同时加入。")
            cat[key] = entry
            pending_cache.append(entry)

    search_trace = agent.trace if agent else []
    online_notes = {}
    reply = ""
    listed = False
    resolved_ops = []
    batch_notice = ""
    for op, value in ops:
        chat_turns.check()
        if op == "reply":
            reply = value
            continue
        if op in ("recommend", "recommend_shaders", "next_batch"):
            if len(ops) != 1:
                fail("请将推荐和改包分为两次发送")
            if op == "next_batch" and agent:
                agent.progress("换一批光影包" if value[0] == "shader" else "换一批 Mod", tool=op)
            reply, listed = recommend(op, service.provider, cfg, b.value, value, cat, s, limit, search_trace)
            if agent and not listed:
                kind = s["_pools"]["last"]
                if s["_pools"][kind]["remaining"]:
                    agent.meta["more_candidates"] = kind
            continue
        if op == "choose" and (value in shown_shaders or b.op == "preview_add"):
            key, entry = verify_shader_choice(shown_shaders.get(value) if agent else None, b.context)
            verified_shaders[key] = entry
            resolved_ops.append(("add_shader", key))
            continue
        if op == "choose" or (
            op == "add"
            and (agent or value in cat or value == "iris")
            and value not in s["mods"]
        ):
            shown = s.get(
                "recommendations",
                [s["recommendation"]] if s.get("recommendation") else [],
            )
            if agent and not b.context.online and value not in cat:
                fail("该 Mod 未缓存，请先开启联网。")
            if op == "choose" and not any(item["slug"] == value for item in shown):
                fail("推荐列表已更新，请重新选择")
            if agent and not b.context.online:
                resolved_ops.append(("add", value))
            else:
                target, newly = resolve_selection(service.provider, value, cat, s)
                stage(newly)
                resolved_ops.append(("add", target["slug"]))
            continue
        if op not in ("search_add", "preview_mod_batch"):
            resolved_ops.append((op, value))
            continue
        if isinstance(value, str) and (not value.strip() or len(value) > 120):
            fail("搜索关键词无效，请重新描述玩法")
        batch = op == "preview_mod_batch"
        matches, scope = select_mods(
            service.provider,
            cfg,
            b.value,
            value,
            cat,
            s,
            limit,
            check_current_pack=len(ops) == 1,
            trace=search_trace,
            batch=batch,
        )
        no_match = "本轮没有找到有资料支持且兼容的 Mod。" + scope
        if not matches:
            fail((scope if batch else no_match) + "草稿未修改，请换个关键词或放宽条件。")
        if batch:
            batch_notice = scope or f"已筛选 {len(matches)} 个可一起加入的 Mod。"
            agent.meta["sources"] = [{"slug": m["slug"], "title": m["title"]} for m, _, _ in matches]
        for target, newly, reason in matches:
            stage(newly)
            slug = target["slug"]
            online_notes[slug] = (
                ("加入 " if batch else "联网匹配并加入 ") + target["title"] + ("。" + reason if reason else "")
            )
            resolved_ops.append(("add", slug))
    ops = resolved_ops
    changes = []
    mods = s["mods"].copy()
    locks = s["locks"].copy()
    if ops == [("undo", "")] or b.op == "undo":
        mods, locks = _undo(s)
        changes = ["已撤销上一轮"]
    elif ops:
        shader_edits = [(op, value) for op, value in ops if op in SHADER_OPS]
        _edit_mods(ops, cat, mods, locks, online_notes, changes)
        previous = pack_service.packed_draft(s)
        if shader_edits:
            staged = {
                **s,
                "mods": mods,
                "locks": locks,
                "pins": dict(s.get("pins") or {}),
            }
            staged["pins"].update({entry["slug"]: entry for entry in pending_cache})
            with db.connect() as c:
                changes.extend(
                    shaderpacks.edit_selection(
                        staged, shader_edits, shaders.catalog(c, u["id"]) | verified_shaders
                    )
                )
                if staged["shaders"] and any(
                    op == "add_shader" for op, _ in shader_edits
                ):
                    _, newly, _ = shaderpacks.prepare_iris(staged, cat, service, c)
                    stage(newly)
                    for key in staged["mods"]:
                        if key not in mods:
                            if ("remove", key) in ops:
                                fail("光影包仍需要 " + cat[key]["title"])
                            changes.append("补齐依赖 " + cat[key]["title"])
                    mods = staged["mods"]
            s = staged
        _check_dependencies(s, ops, cat, mods, changes)
        if pending_cache:
            for item in pending_cache:
                key = item["slug"]
                if (
                    key in previous["mods"]
                    and original_cat[key].get("id") != item["id"]
                ):
                    previous["pins"] = {
                        **previous.get("pins", {}),
                        key: original_cat[key],
                    }
                    changes.append(f"更新 {item['title']} 到 {item['version']}")
            s["pins"] = {
                **s.get("pins", {}),
                **{x["slug"]: x for x in pending_cache if x["slug"] in mods},
            }
        if changes:
            s["history"] = pack_service.history_with(s, previous)
        if s.get("pins"):
            s["pins"] = {key: item for key, item in s["pins"].items() if key in mods}
    # Explicit edits and legacy non-preview commands may change the live pack.
    # Model answers and pending suggestions only append to their conversation.
    write_pack = not is_turn or (agent is None and bool(ops) and not reply)
    if not reply:
        s.update(mods=mods, locks=locks, last="；".join(changes) or "已符合要求")
    question = "预览加入 " + agent.ref.title if b.op == "preview_add" else b.value
    if agent and not reply:
        original = before_pack | conversation
        if changes:
            agent.meta["plan"], plan = assistant_plans.preview(
                original, s, pending_cache, changes
            )
            reply = batch_notice + "请确认以下草稿修改。"
        else:
            reply = "草稿已符合要求，无需修改。"
        s = original
        pending_cache = []
    if is_turn:
        _append_message(s, question, reply, listed, search_trace, agent, plan, b)
    with chat_turns.commit(), db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if replay(c):
            return snapshot(c)
        if b.request_id:
            c.execute(
                "INSERT INTO pack_requests VALUES(?,?,?,?)",
                (u["id"], b.request_id, b.op, retry_value),
            )
        if plan or write_pack:
            pack_service.begin_edit(c, uid, expected=before_pack)
        if is_turn:
            ai_conversations.append(c, uid, s, revision)
            if plan:
                assistant_plans.store(c, uid, plan)
        elif b.op == "choose":
            ai_conversations.check_version(c, uid, s["thread_id"], revision)
        if write_pack:
            if pending_cache:
                app.state.catalog_service.save_entries(c, pending_cache)
            pack = {key: value for key, value in s.items() if key not in ai_conversations.CHAT_FIELDS}
            pack_service.save_draft(c, uid, pack)
        return snapshot(c)
