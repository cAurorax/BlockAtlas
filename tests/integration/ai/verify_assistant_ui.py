"""Real browser/client/server. Only outbound provider traffic is simulated."""
import json
import time

from tests.support.assistant_fixture import fixture as base
from tests.support.browser import run_browser


def fixture(app):
    base(app)
    from atlas.ai import settings as ai_settings
    from atlas.ai import vision
    # Exercise the same model for image input without sending samples off-device.
    original = ai_settings.player_config
    def multimodal(db, kind, uid, **options):
        cfg = original(db, "text", uid, **options)
        cfg.options.supports_images = True
        return ai_settings.image_config(cfg) if kind == "vision" else cfg
    ai_settings.player_config = multimodal
    vision.model = lambda frame, question, catalog, cfg: ("画面线索", [], [])
    provider = app.state.catalog_service.provider
    provider.project_info = lambda slug: {"slug": slug, "title": "JEI", "body": "Recipe browser\n\nCrafting table instructions\n\nExtra information"}

    def invoke(cfg, body, **kwargs):
        user = json.loads(body["messages"][1]["content"])
        history = body["messages"][2:]
        available = {x["function"]["name"] for x in body["tools"]}
        facts = {}
        for msg in history:
            if msg["role"] == "tool":
                facts[msg["tool_call_id"]] = json.loads(msg["content"])

        def call(name, **params):
            assert name in available
            return {"id": name, "function": {"name": name, "arguments": json.dumps(params)}}
        def tools(*functions):
            time.sleep(.12)
            return {"tool_calls": list(functions)}
        if user["request"] == "等待时停止":
            time.sleep(1.8)
            return {"content": "过期回复"}
        if user["request"] == "输出时打断":
            ai_settings.live_events.get()({"delta": "已经生成一部分"})
            time.sleep(1.8)
            return {"content": "不应保存"}
        if user["request"] == "工具中停止" and facts:
            time.sleep(1.8)
            return tools(call("edit_pack", operations=[{"op": "add", "value": "appleskin"}]))
        if not facts:
            requested = [call("get_current_page")]
            if user["selection"]:
                requested.append(call("read_selection"))
            return tools(*requested)
        page = facts["get_current_page"]["page"]
        ref = facts.get("read_selection") or {}
        kind = (user["selection"] or {}).get("kind")
        if kind in ("excerpt", "draft"):
            if kind == "draft":
                assert ref["title"] == "草稿标题" and ref["tags"] == ["原标签"]
            else:
                assert not ref.get("title") and not ref["tags"]
            return tools(call("suggest_post", title="山的那边", text="修改过的正文", tags="模组,探索"))
        if "分析当前草稿的依赖关系" in user["request"]:
            if "inspect_dependencies" not in facts:
                return tools(call("inspect_dependencies"))
            graph = facts["inspect_dependencies"]
            assert "sodium" in str(graph) and "fabric-api" not in str(graph)
            return {"content": "当前草稿的依赖检查完成。"}
        if "检查我的整合包草稿" in user["request"]:
            if "inspect_pack" not in facts:
                return tools(call("inspect_pack"))
            assert "sodium" in str(facts["inspect_pack"])
            return {"content": "已检查草稿内容。"}
        if "JVM 参数" in user["request"]:
            if "inspect_jvm" not in facts:
                return tools(call("inspect_jvm"))
            return tools(call("suggest_jvm", arguments="-XX:+UseG1GC -XX:MaxGCPauseMillis=150",
                              reason="使用 G1 垃圾回收器，可选 150 毫秒的停顿目标。"))
        if "把它加进草稿" in user["request"]:
            assert user["selection"] is None and "read_selection" not in available
            assert user["recent_mod"]["slug"] == "jei"
            return tools(call("edit_pack", operations=[{"op": "add", "value": user["recent_mod"]["slug"]}]))
        if "改包" in user["request"]:
            if "inspect_pack" not in facts:
                return tools(call("inspect_pack"))
            assert "sodium" in str(facts["inspect_pack"])
            return tools(call("edit_pack", operations=[{"op": "add", "value": "appleskin"}]))
        answer = page
        if kind == "mod":
            if user["online"] and "search_web" not in facts:
                return tools(call("search_web", query=ref["slug"]), call("read_project", slug=ref["slug"]))
            answer += " " + ref["title"] + " " + str(ref.get("version", ""))
            if user["online"]:
                answer += " " + facts["read_project"]["body"]
            else:
                assert "search_web" not in available
        if kind in ("image", "frame"):
            answer += " " + ref["mode"] + " " + str(ref["size"])
        emit = ai_settings.live_events.get()
        for word in answer.split():
            emit({"delta": word + " "})
            time.sleep(.05)
        return {"content": answer}
    ai_settings.request_message = invoke
    ai_settings.request_chat = lambda cfg, body, **kwargs: "JEI 配方查询" if "JEI" in str(body) else "工坊问答"


if __name__ == "__main__":
    run_browser("ai/assistant.cjs", prepare=fixture)
