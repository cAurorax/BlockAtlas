"""Deterministic model and resource responses for assistant UI suites."""

import json
import time


def fixture(app):
    from atlas.ai import settings as ai_settings

    with app.state.db.connect() as c:
        users = {name: uid for uid, name in c.execute("SELECT id,username FROM users")}
        items = app.state.catalog_service.list_cached(c)
    provider = app.state.catalog_service.provider

    def search(query, limit=8, **kwargs):
        time.sleep(0.10)
        return [items["jei"], items["appleskin"]][:limit]

    provider.project_info = lambda slug: {"slug": slug, "body": "Modrinth project page"}
    provider.search = search
    provider._query_modrinth = lambda query, limit, **kwargs: (search(query, limit), 2)

    config = ai_settings.player_config

    def player_config(db, kind, uid, **options):
        if kind == "text" and uid in {users["bob"], users["carol"]} and not options:
            return ai_settings.Config("fixture", "https://example.invalid", "", True, "env")
        return config(db, kind, uid, **options)

    def message(cfg, body, **kwargs):
        request = json.loads(body["messages"][1]["content"])["request"]
        emit = ai_settings.live_events.get()
        if "配方" in request:
            return {"tool_calls": [{"function": {"name": "recommend", "arguments": '{"query":"recipe"}'}}]}
        chunks = ["你", "好", "，", "这", "是", "工", "坊", "。"]
        for char in chunks:
            emit({"delta": char})
            time.sleep(0.065)
        return {"content": "".join(chunks)}

    def rank(cfg, body, **kwargs):
        # Keep the streamed search open for the workbench / workshop round trip.
        time.sleep(2)
        return json.dumps({"matches": [{"slug": "jei", "reason": "在背包旁边查看配方。"}]})

    ai_settings.player_config = player_config
    ai_settings.request_message = message
    ai_settings.request_chat = rank
