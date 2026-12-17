"""Exercise real process watching and chat attachments with disposable logs."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from atlas.ai import settings as ai_settings
from atlas.launch import java, log_analysis, routes, runtime, spec
from tests.support.browser import run_browser


def run():
    failures = iter([
        "java.lang.OutOfMemoryError: Java heap space",
        "java.lang.UnsupportedClassVersionError: test case " + "B" * 120,
        "Incompatible mods found! Mod resolution failed",
    ])

    def build(_db, settings, _draft, _java, _user):
        line = "\n".join([
            "[10:00:00] [main/INFO]: not-selected-before",
            "[10:00:01] [main/INFO]: 正在加载 Fabric",
            "[10:00:02] [main/WARN]: token=hidden-fixture-key",
            "[10:00:03] [main/ERROR]: " + next(failures),
            "[10:00:04] [main/INFO]: not-selected-after",
        ])
        script = "import sys;sys.stdout.buffer.write(" + repr((line + "\n").encode()) + ");raise SystemExit(7)"
        return [sys.executable, "-I", "-c", script], {
            **settings, "jvm_args": ["-Dtest=" + str(i) for i in range(5)],
        }

    # Only this route uses the stub command. Never run Java or a native dialog.
    def start(*args, **kwargs):
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        return subprocess.Popen(*args, **kwargs)

    def invoke(cfg, body, **kwargs):
        user = json.loads(body["messages"][1]["content"])
        if not user.get("selection"):
            assert "selection_data" not in user and user["history"]
            return {"content": "上次建议：" + user["history"][-1][1]}
        tools = {tool["function"]["name"] for tool in body["tools"]}
        assert not tools.intersection({"edit_pack", "search_web", "read_project", "recommend"})
        assert user["selection"] == {"kind": "log", "label": "启动日志"}
        evidence = user["selection_data"]
        assert not evidence["path"] and "hidden-fixture" not in str(body)
        if "selected_lines" in evidence:
            rows = evidence["selected_lines"]
            assert set(evidence) == {"path", "selected_lines"}
            assert [row["n"] for row in rows] == [12, 13, 14], rows
            assert "正在加载 Fabric" in rows[0]["text"]
            assert "token=<redacted>" in rows[1]["text"]
            assert "UnsupportedClassVersionError" in rows[2]["text"]
            assert "not-selected" not in str(evidence)
            return {"content": "选中日志已核对 " + user["request"]}
        if "=== BlockAtlas launch ===" in str(evidence):
            assert evidence["meta"]["exit_code"] == 7
        result = log_analysis.local_diagnosis(evidence)
        text = "关于“" + user["request"] + "”\n"
        text += "\n".join(item["symptom"] for item in result["causes"])
        text += "\n" + result["next_steps"][0]
        ai_settings.live_events.get()({"delta": text})
        return {"content": text}

    def pick(folder, **kwargs):
        other = folder.parent / "other.log"
        other.write_text("[main/ERROR]: java.lang.OutOfMemoryError: Java heap space", encoding="utf-8")
        return str(other)

    process_api = SimpleNamespace(Popen=start, STDOUT=subprocess.STDOUT, list2cmdline=subprocess.list2cmdline)
    with (
        patch.object(runtime, "install_state", return_value={
            "state": "ready", "launchable": True, "detail": "游戏本体与加载器已就绪",
            "minecraft": spec.MINECRAFT_VERSION, "loader": spec.LOADER, "loader_version": spec.LOADER_VERSION,
        }),
        patch.object(java, "resolve_java", return_value=sys.executable),
        patch.object(runtime, "build_command", side_effect=build),
        patch.object(routes, "subprocess", process_api),
        patch.object(routes.dialogs, "choose_open_path", side_effect=pick),
        patch.dict(ai_settings.development_defaults, text=ai_settings.Config(
            "测试模型", "https://example.invalid", "", True, "env")),
        patch.object(ai_settings, "request_message", side_effect=invoke),
        patch.object(ai_settings, "request_chat", return_value="启动失败排查"),
    ):
        run_browser("launch/diagnosis.cjs")


if __name__ == "__main__":
    run()
