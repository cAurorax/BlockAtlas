"""Unit and HTTP integration tests for in-game AI console command proposals."""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx2 as http

from atlas.ai.tools.game_commands import validate_commands
from tests.support.server import serve


def check_validator() -> None:
    valid_cases = [
        ("summon minecraft:iron_golem ^ ^ ^3 {CustomName:'\"工坊守卫\"'}", 1),
        ("/give @s minecraft:diamond_sword 1", 1),
        ("time set day\nweather clear\neffect give @s minecraft:speed 60 1", 3),
        ("fill ~-2 ~ ~-2 ~2 ~3 ~2 minecraft:oak_planks hollow", 1),
        ("gamerule keepInventory true\ngamerule randomTickSpeed 10", 2),
        ("gamemode creative\ntp @s ^ ^ ^5\ntitle @s title {\"text\":\"欢迎\"}", 3),
        ("effect give @e[type=minecraft:zombie,distance=..10] minecraft:glowing 30 0", 1),
        ("xp add @s 100 points\nclear @s minecraft:dirt 1\nsetblock ^ ^ ^2 minecraft:torch", 3),
        ("playsound minecraft:entity.experience_orb.pickup master @s", 1),
        ("\n".join(["summon minecraft:pig ~ ~ ~"] * 8), 8),
    ]
    for raw, expected_len in valid_cases:
        cleaned, err = validate_commands(raw)
        assert err is None and cleaned is not None, f"Expected valid for {raw!r}, got {err!r}"
        assert len(cleaned) == expected_len, (raw, cleaned)
        assert all(not cmd.startswith("/") for cmd in cleaned), cleaned

    invalid_cases = [
        "",
        "   \n  ",
        "/stop",
        "op Steve",
        "ban Steve",
        "kill @e",
        "give @a minecraft:diamond 1",
        "give Steve minecraft:diamond 1",
        "enchant @a minecraft:sharpness 5",
        "clear @a",
        "tp @a ~ ~ ~",
        "tp @e ~ ~ ~",
        "tp @s @e[type=zombie]",
        "tp @p ~ ~ ~",
        "gamemode creative @a",
        "effect give @e minecraft:instant_damage 1 1",
        "effect give @a minecraft:speed 10 1",
        "gamerule randomTickSpeed 999999",
        "gamerule randomTickSpeed -1",
        "gamerule commandBlockOutput false",
        "fill ~-20 ~-20 ~-20 ~20 ~20 ~20 minecraft:air",
        "fill 0 ~0 0 2 2 2 minecraft:stone",
        "title @a title {\"text\":\"hi\"}",
        "playsound minecraft:entity.pig.ambient master @a",
        "summon minecraft:pig ~ ~ ~ " + "x" * 260,
        "\n".join(["summon minecraft:pig ~ ~ ~"] * 9),
        "time set day\x00stop",
    ]
    for raw in invalid_cases:
        cleaned, err = validate_commands(raw)
        assert cleaned is None and err, f"Expected rejection for {raw!r}, got {cleaned!r}"


def _build_app(root: Path):
    os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
    from atlas.application import create_application

    return create_application(root / "standalone")


def _events(resp):
    assert resp.is_success, (resp.status_code, resp.text)
    return [json.loads(line) for line in resp.iter_lines() if line]


def check_http() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        app = _build_app(Path(tmp))
        from atlas.ai import settings as ai_settings
        from atlas.launch import game_chat, java, mods_sync, routes, runtime

        class Process:
            pid = 5151
            code = None

            def poll(self):
                return self.code

        secret = secrets.token_hex(16)
        cfg = ai_settings.Config("cmd-model", "https://example.invalid", secret, True, "env")
        state = {"mode": "propose", "calls": 0, "seen_tools": []}

        def stub_model(active, payload, timeout=30):
            names = {t["function"]["name"] for t in payload.get("tools") or []}
            state["seen_tools"].append(names)
            if state["mode"] == "propose":
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_cmd_1",
                            "function": {
                                "name": "suggest_game_commands",
                                "arguments": json.dumps(
                                    {
                                        "commands": "/summon minecraft:iron_golem ^ ^ ^3\ntime set day",
                                        "summary": "将在你面前召唤铁傀儡并将时间调为白天。",
                                    },
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                }
            if state["mode"] == "retry":
                state["calls"] += 1
                if state["calls"] == 1:
                    return {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_bad",
                                "function": {
                                    "name": "suggest_game_commands",
                                    "arguments": json.dumps(
                                        {"commands": "/stop", "summary": "停止"}, ensure_ascii=False
                                    ),
                                },
                            }
                        ],
                    }
                last_tool = json.loads(payload["messages"][-1]["content"])
                assert "error" in last_tool and "不支持的指令" in last_tool["error"], last_tool
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_ok",
                            "function": {
                                "name": "suggest_game_commands",
                                "arguments": json.dumps(
                                    {
                                        "commands": "weather clear",
                                        "summary": "已改为将天气调整为晴天。",
                                    },
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                }
            if state["mode"] == "double_fail":
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call_fail_{secrets.token_hex(3)}",
                            "function": {
                                "name": "suggest_game_commands",
                                "arguments": json.dumps(
                                    {"commands": "/op @s", "summary": "提权"}, ensure_ascii=False
                                ),
                            },
                        }
                    ],
                }
            return {"content": "当前世界未开启作弊，无法执行指令。"}

        snapshot_off = {
            "time_of_day": 1000,
            "fixed_time": False,
            "health": 20,
            "max_health": 20,
            "food": 20,
            "level": 0,
            "armor": 0,
            "main_hand": "minecraft:air",
            "dimension": "minecraft:overworld",
            "biome": "minecraft:plains",
            "can_run_commands": False,
        }
        snapshot_on = {**snapshot_off, "can_run_commands": True}

        with (
            serve(app) as origin,
            http.Client(base_url=origin, trust_env=False) as web,
            http.Client(base_url=origin, trust_env=False) as mod,
            patch.dict(ai_settings.development_defaults, text=cfg),
            patch.object(ai_settings, "request_message", side_effect=stub_model),
        ):
            acc = {"username": "cmd_tester", "password": "Disposable123"}
            assert web.post("/api/auth/register", json={**acc, "nickname": "CmdTester"}).is_success
            assert web.post("/api/auth/login", json=acc).is_success
            with (
                patch.object(java, "resolve_java", return_value=sys.executable),
                patch.object(java, "_java_release", return_value={"version": "17"}),
                patch.object(mods_sync, "ensure_fabric_api"),
                patch.object(runtime, "require_installed"),
                patch.object(
                    runtime,
                    "build_command",
                    return_value=(
                        [sys.executable, "test"],
                        {
                            "memory_mb": 2048,
                            "memory_mode": "manual",
                            "username": "Steve",
                            "width": 960,
                            "height": 600,
                            "jvm_args": [],
                        },
                    ),
                ),
                patch.object(routes.subprocess, "Popen", return_value=Process()),
            ):
                assert web.post("/api/launch/start", json={"game_chat": True}).is_success
            from atlas.launch.process import GAMES

            token = GAMES.get().chat_grant.token
            mod.headers.update({"X-BlockAtlas-Game": token})
            root = game_chat.ROOT

            # 1) Permission off -> tool must not be exposed
            state["mode"] = "no_perm"
            out = _events(
                mod.post(
                    root + "/send",
                    json={
                        "thread_id": "main",
                        "request_id": "req-off",
                        "value": "帮我刷一只铁傀儡",
                        "game_state": snapshot_off,
                    },
                )
            )
            assert out[-1].get("done"), out
            assert "suggest_game_commands" not in state["seen_tools"][-1]
            assert not any("commands" in e for e in out)

            # 2) Permission on -> tool exposed, streams commands event before done, persists metadata
            state["mode"] = "propose"
            out = _events(
                mod.post(
                    root + "/send",
                    json={
                        "thread_id": "main",
                        "request_id": "req-on",
                        "value": "在我面前刷一只铁傀儡并调成白天",
                        "game_state": snapshot_on,
                    },
                )
            )
            assert "suggest_game_commands" in state["seen_tools"][-1]
            cmd_events = [e["commands"] for e in out if "commands" in e]
            assert len(cmd_events) == 1, out
            assert cmd_events[0]["commands"] == ["summon minecraft:iron_golem ^ ^ ^3", "time set day"]
            assert out[-1].get("done"), out
            assert out.index({"commands": cmd_events[0]}) < out.index({"done": True})

            # Backward-compatible game-chat state format
            msgs = mod.get(root).json()["messages"]
            assert len(msgs[-1]) == 2 and msgs[-1][0] == "在我面前刷一只铁傀儡并调成白天"
            # Full web history preserves metadata
            web_msgs = web.get("/api/pack").json()["messages"]
            assert web_msgs[-1][4]["game_commands"] == cmd_events[0]

            # 3) Single invalid command triggers bounded retry and recovers
            state["mode"] = "retry"
            state["calls"] = 0
            out = _events(
                mod.post(
                    root + "/send",
                    json={
                        "thread_id": "main",
                        "request_id": "req-retry",
                        "value": "把天气变晴",
                        "game_state": snapshot_on,
                    },
                )
            )
            assert state["calls"] == 2
            cmd_events = [e["commands"] for e in out if "commands" in e]
            assert cmd_events == [{"summary": "已改为将天气调整为晴天。", "commands": ["weather clear"]}]
            assert out[-1].get("done"), out

            # 4) Repeated invalid commands fail safely with 422 error event
            state["mode"] = "double_fail"
            out = _events(
                mod.post(
                    root + "/send",
                    json={
                        "thread_id": "main",
                        "request_id": "req-fail",
                        "value": "给我 OP",
                        "game_state": snapshot_on,
                    },
                )
            )
            assert "error" in out[-1] and "安全校验" in out[-1]["error"], out
            assert not any("commands" in e for e in out)


def main() -> None:
    check_validator()
    check_http()
    print("verify_game_commands: OK")


if __name__ == "__main__":
    main()
