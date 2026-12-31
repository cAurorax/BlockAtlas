"""Model protocol loop. Tool execution never writes to the database."""

import json

from fastapi import HTTPException

from atlas.ai import settings as ai_settings
from atlas.ai.conversations import turns as chat_turns
from atlas.ai.limits import MAX_BATCH_CALLS, MAX_TOOL_ROUNDS, TOOL_TIMEOUT
from atlas.ai.recommendations.queries import SEARCH_TOOLS
from atlas.ai.validation import ToolInputError

from .capabilities import JVM_ALLOWED
from .lookups import resolve_reads
from .protocol import append_result, validated_calls
from .recommendation_batch import WRITES, plan_searches


def _plan(session, calls, functions):
    if not isinstance(calls, list):
        raise ValueError()
    if len(calls) > MAX_BATCH_CALLS:
        raise HTTPException(422, "本轮请求的工具过多，请减少比较的项目数。草稿未修改。")
    names = {c["function"]["name"] for c in calls}
    unavailable = names - functions.keys()
    if unavailable:
        if unavailable & (SEARCH_TOOLS | {"search_web", "read_project"}) and not getattr(session.context, "online", True):
            raise HTTPException(422, "联网搜索已关闭，请开启联网后再查询资源。草稿未修改。")
        raise HTTPException(422, "当前页面或引用未开放模型请求的工具。请检查选区和工具模式。草稿未修改。")
    if names & SEARCH_TOOLS:
        plan, reads = plan_searches(calls, functions, session.question, session.draft.get("_pools", {}))
        if names & WRITES or ("preview_mod_batch" in names and plan.groups[0].operation != "preview_mod_batch"):
            session.progress("仅查找资源，未执行额外修改")
        return reads, None, plan
    parsed = validated_calls(calls, functions)
    writes = [(c, a) for c, a in parsed if c["function"]["name"] in WRITES]
    if len(writes) > 1:
        raise HTTPException(422, "一次只能确认一种修改，请先选择修改草稿、启动参数或动态。")
    return [(c, a) for c, a in parsed if c["function"]["name"] not in WRITES], next(iter(writes), None), None


def _record(messages, response, results, turn):
    assistant = {"role": "assistant", "content": response.get("content") or "", "tool_calls": []}
    if response.get("reasoning_content"):
        assistant["reasoning_content"] = response["reasoning_content"]
    messages.append(assistant)
    for n, (call, result) in enumerate(results):
        append_result(messages, assistant, call, result, fallback_id=f"call_{turn}_{n}")


def dispatch(session, cfg, payload):
    functions, user = session.prepare(payload)
    messages = payload["messages"]
    retried_jvm = False
    retried_commands = False
    for turn in range(MAX_TOOL_ROUNDS + 1):
        if turn == MAX_TOOL_ROUNDS:
            payload["tool_choice"] = "none"
        chat_turns.check()
        # Some compatible providers reject forced tool_choice. Do not stream
        # an ungrounded first reply when the player explicitly requested search.
        must_search = session.context.wiki and turn == 0
        if must_search and (emit := ai_settings.live_events.get()):
            emit({"status": "正在准备原版 Wiki 检索…"})
            token = ai_settings.live_events.set(None)
            try:
                response = ai_settings.request_message(cfg, payload, timeout=TOOL_TIMEOUT)
            finally:
                ai_settings.live_events.reset(token)
        else:
            response = ai_settings.request_message(cfg, payload, timeout=TOOL_TIMEOUT)
        chat_turns.check()
        calls = response.get("tool_calls") or []
        if must_search and not calls:
            user["wiki_data"] = session.read("search_vanilla_wiki", {"query": session.question})
            messages[1]["content"] = json.dumps(user, ensure_ascii=False)
            payload["tool_choice"] = "none"
            continue
        if not calls:
            return response
        if turn == MAX_TOOL_ROUNDS or payload.get("tool_choice") == "none":
            raise HTTPException(422, "本轮工具查询已结束，请缩小问题范围后继续。")
        try:
            reads, write, search = _plan(session, calls, functions)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            raise ToolInputError() from exc
        previous = len(session.results)
        results = resolve_reads(session, reads)
        if search:
            return search
        if write:
            call, args = write
            name = call["function"]["name"]
            if name == "edit_pack":
                session.progress("校验草稿修改", tool=name)
                return {"tool_calls": [call]}
            if reads and len(session.results) > previous:
                # The model proposed a change before it saw the underlying data.
                results.append((call, {"deferred": "请先依据本轮读取的资料核对建议，再单独提交建议。"}))
            elif name == "suggest_post":
                try:
                    return session.suggest_post(args)
                except ValueError as exc:
                    raise ToolInputError() from exc
            elif name == "suggest_game_commands":
                try:
                    suggestion, err = session.suggest_game_commands(args)
                except ValueError as exc:
                    raise ToolInputError() from exc
                if suggestion:
                    return suggestion
                if retried_commands:
                    raise HTTPException(422, f"建议的游戏指令未通过安全校验：{err}")
                retried_commands = True
                session.progress("重新调整游戏指令", tool=name)
                results.append(
                    (
                        call,
                        {
                            "error": (
                                f"指令未通过校验：{err}。"
                                "请按允许的指令格式、单条不超过 256 字符重新调用 suggest_game_commands。"
                            )
                        },
                    )
                )
            else:
                try:
                    suggestion = session.suggest_jvm(args)
                except ValueError as exc:
                    raise ToolInputError() from exc
                if suggestion:
                    return suggestion
                if retried_jvm:
                    raise HTTPException(422, "建议中有不支持的 JVM 参数，未修改配置。请改用常用的垃圾回收参数。")
                retried_jvm = True
                session.progress("重新筛选支持的 JVM 参数", tool=name)
                results.append((call, {"error": "包含不支持的参数，请仅用允许的选项重新调用 suggest_jvm。",
                                       "allowed": JVM_ALLOWED}))
        elif turn and previous == len(session.results):
            # Repeated reads still get matching tool responses, then a text-only turn.
            payload["tool_choice"] = "none"
        _record(messages, response, results, turn)
        if emit := ai_settings.live_events.get():
            emit({"reset": True, "status": "正在整理资料…"})
    raise ValueError()
