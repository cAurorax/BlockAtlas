"""Isolated checks for the launch feature: Java discovery, memory planning,
settings persistence, command assembly, process control and safety rails."""
import hashlib
import json
import os
import re
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    data_dir = Path(tmp) / "data"
    game_root = Path(tmp) / "mvp"
    os.environ["ATLAS_DATA"] = str(data_dir)
    os.environ["ATLAS_MVP_ROOT"] = str(game_root)
    os.environ["ATLAS_ALLOW_REMOTE_LAUNCH"] = "1"

    from atlas import launch as launcher
    from atlas.ai import settings as ai_settings
    from scripts.seed import app, seed

    seed()

    # --- fake installed runtime ---------------------------------------------
    minecraft = launcher.minecraft_dir()
    assert launcher.install_state()["minecraft_dir"] == str(minecraft)
    from tests.support.installed import fake_runtime
    fake_runtime()
    (minecraft / "mods").mkdir(parents=True)
    for index in range(3):
        from tests.support.installed import mod_jar
        (minecraft / "mods" / f"demo-{index}.jar").write_bytes(mod_jar(f"demo-{index}"))

    # --- pure helpers -------------------------------------------------------
    assert launcher.offline_uuid("Steve") == "5627dd98-e6be-3c21-b8a8-e92344183641"
    assert launcher.offline_uuid("Steve") == launcher.offline_uuid("Steve")
    assert launcher.java._major("1.8.0_401") == 8
    assert launcher.java._major("1.7.0_80") == 7
    assert launcher.java._major("17.0.9") == 17 and launcher.java._major("21") == 21

    # custom JVM arguments: quoting is preserved, memory/structure flags rejected
    assert launcher.parse_jvm_args("") == []
    assert launcher.parse_jvm_args("  -XX:+UseG1GC   ") == ["-XX:+UseG1GC"]
    from atlas.launch.settings import is_assistant_jvm_arg
    for token in ["-XX:+UseG1GC", "-XX:-DisableExplicitGC", "-XX:G1HeapRegionSize=8M",
                  "-Dfile.encoding=UTF-8", "-XX:MaxGCPauseMillis=200", "-XX:ParallelGCThreads=4"]:
        assert is_assistant_jvm_arg(token), token
    for token in ["-Xmx1G", "-XX:+UseG1GC -jar app", "-XX:G1ReservePercent=51",
                  "-XX:MaxGCPauseMillis=0", "-XX:ParallelGCThreads=65", "-Dpath=abc",
                  "-XX:+UseZGC\n", "-javaagent:demo.jar", "-XX:OnError=command", None]:
        assert not is_assistant_jvm_arg(token), token
    assert launcher.parse_jvm_args('-Dfoo="hello world" -Xss2m') == [
        "-Dfoo=hello world",
        "-Xss2m",
    ]
    for bad in ("-Xmx8G", "-Xms1G", "-Xmn512M", "-XX:MaxHeapSize=8g", "-jar demo.jar", "-cp lib", "demo"):
        try:
            launcher.parse_jvm_args(bad)
        except ValueError:
            pass
        else:  # pragma: no cover - failure path
            raise AssertionError(f"parse_jvm_args should reject {bad!r}")
    try:
        launcher.parse_jvm_args('-Dfoo="unclosed')
    except ValueError as exc:
        assert "引号" in str(exc)
    else:  # pragma: no cover - failure path
        raise AssertionError("unclosed quote should be rejected")

    # legacy databases get the new column added in place
    import sqlite3

    legacy = sqlite3.connect(":memory:")
    legacy.row_factory = sqlite3.Row
    legacy.execute("CREATE TABLE launch_settings (uid INTEGER PRIMARY KEY, memory_mode TEXT)")
    launcher.ensure_columns(legacy)
    assert "jvm_args" in {
        row["name"] for row in legacy.execute("PRAGMA table_info(launch_settings)")
    }
    legacy.close()

    plan = launcher.recommend_memory(0, {"total_mb": 16384, "available_mb": 16384, "cpus": 8})
    assert plan["suggested_mb"] == 2048, plan
    plan = launcher.recommend_memory(40, {"total_mb": 16384, "available_mb": 16384, "cpus": 8})
    assert plan["suggested_mb"] == 4352, plan
    plan = launcher.recommend_memory(200, {"total_mb": 4096, "available_mb": 4096, "cpus": 4})
    assert plan["suggested_mb"] == 2304, plan
    plan = launcher.recommend_memory(5, {"total_mb": 2048, "available_mb": 2048, "cpus": 2})
    assert plan["suggested_mb"] == 1024, plan
    assert launcher.recommend_memory(0, {})["suggested_mb"] >= launcher.MEMORY_MIN

    # --- fake Java discovery ------------------------------------------------
    fake_java = Path(tmp) / "jdk-21" / "bin" / "java.exe"
    fake_java.parent.mkdir(parents=True)
    fake_java.write_bytes(b"")
    old_java = Path(tmp) / "jdk-8" / "bin" / "java.exe"
    old_java.parent.mkdir(parents=True)
    old_java.write_bytes(b"")

    def fake_release(executable):
        if "jdk-21" in str(executable):
            return {"version": "21.0.7", "vendor": "Eclipse Adoptium", "arch": "amd64"}
        return {"version": "1.8.0_401", "vendor": "Oracle Corporation", "arch": "amd64"}

    with patch.object(launcher.java, "_candidate_paths", return_value=[old_java, fake_java]), patch.object(
        launcher.java, "_java_release", side_effect=fake_release
    ):
        rows = launcher.scan_java()
    assert [row["major"] for row in rows] == [21, 8], rows
    assert rows[0]["path"] == str(fake_java.resolve())

    # --- settings -----------------------------------------------------------
    alice = TestClient(app)
    assert alice.post(
        "/api/auth/login", json={"username": "alice", "password": "Alice123!"}
    ).status_code == 200

    payload = alice.get("/api/launch/settings").json()
    assert payload["state"]["state"] == "ready", payload["state"]
    assert payload["state"]["launchable"] is True
    assert payload["pinned"] == {
        "minecraft": "1.20.1",
        "loader": "fabric",
        "loader_version": "0.19.4",
    }
    assert payload["mods"]["installed"] == 3
    assert payload["settings"]["memory_mode"] == "auto"

    # --- java scan endpoint -------------------------------------------------
    with patch.object(launcher.java, "_candidate_paths", return_value=[old_java, fake_java]), patch.object(
        launcher.java, "_java_release", side_effect=fake_release
    ):
        scan = alice.post("/api/launch/java/scan", json={"store": True})
    assert scan.status_code == 200, scan.text
    found = scan.json()
    assert len(found["found"]) == 2
    assert len(found["items"]) == 2
    assert found["items"][0]["major"] == 21

    rec = alice.get("/api/launch/java/recommended").json()
    assert rec["path"] == str(fake_java.resolve()), rec
    assert rec["exists"] is True
    # The manual ceiling follows this machine's RAM, so derive the test value
    # from the API instead of hard-coding a number that may not fit.
    cap = int(payload["limits"]["memory_max"])
    assert cap >= launcher.MEMORY_MIN
    memory = min(6144, cap)

    saved = alice.put(
        "/api/launch/settings",
        json={
            "memory_mode": "manual",
            "memory_mb": memory,
            "width": 1920,
            "height": 1080,
            "java_path": str(fake_java.resolve()),
            "username": "Steve",
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["settings"]["memory_mb"] == memory
    assert alice.get("/api/launch/settings").json()["settings"]["width"] == 1920

    # invalid input is rejected
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": 512, "width": 1280, "height": 720,
              "java_path": "", "username": "Steve"},
    ).status_code == 422
    # manual memory above this machine's ceiling
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": cap + 256, "width": 1280, "height": 720,
              "java_path": "", "username": "Steve"},
    ).status_code == 422
    # any Java the player picks is accepted; the version is informational only
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": memory, "width": 1920, "height": 1080,
              "java_path": str(old_java.resolve()), "username": "Steve"},
    ).status_code == 200
    assert alice.get("/api/launch/settings").json()["settings"]["java_path"] == str(
        old_java.resolve()
    )
    # put the modern JDK back for the launch checks below
    custom_jvm = '-XX:+UseG1GC -XX:MaxGCPauseMillis=50 "-Ddemo.name=Block Atlas"'
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": memory, "width": 1920, "height": 1080,
              "jvm_args": custom_jvm,
              "java_path": str(fake_java.resolve()), "username": "Steve"},
    ).status_code == 200
    assert alice.get("/api/launch/settings").json()["settings"]["jvm_args"] == custom_jvm
    # flags owned by the dedicated settings or by the launcher itself are rejected
    for bad in ("-Xmx8G", "-Xms1G", "-jar demo.jar", "-cp lib", "not-a-flag"):
        rejected = alice.put(
            "/api/launch/settings",
            json={"memory_mode": "manual", "memory_mb": memory, "width": 1920, "height": 1080,
                  "jvm_args": bad, "java_path": str(fake_java.resolve()), "username": "Steve"},
        )
        assert rejected.status_code == 422, (bad, rejected.text)
    assert alice.get("/api/launch/settings").json()["settings"]["jvm_args"] == custom_jvm
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": 4096, "width": 100, "height": 720,
              "java_path": "", "username": "Steve"},
    ).status_code == 422
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "weird", "memory_mb": 4096, "width": 1280, "height": 720,
              "java_path": "", "username": "Steve"},
    ).status_code == 422
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": 4096, "width": 1280, "height": 720,
              "java_path": "", "username": "bad name!"},
    ).status_code == 422
    assert alice.put(
        "/api/launch/settings",
        json={"memory_mode": "manual", "memory_mb": 4096, "width": 1280, "height": 720,
              "java_path": str(Path(tmp) / "missing-java.exe"), "username": "Steve"},
    ).status_code == 422

    # another user keeps their own defaults
    bob = TestClient(app)
    assert bob.post(
        "/api/auth/login", json={"username": "bob", "password": "Bob12345!"}
    ).status_code == 200
    assert bob.get("/api/launch/settings").json()["settings"]["memory_mb"] == 4096

    # --- command assembly ---------------------------------------------------
    captured = {}

    class FakeCommand:
        @staticmethod
        def get_minecraft_command(version, directory, options):
            captured.update(version=version, directory=directory, options=options)
            return [options.get("executablePath", "java"), "-version"]

    class FakeMcl:
        command = FakeCommand()

    with patch.object(launcher.spec, "_mcl", return_value=FakeMcl()):
        command, effective = launcher.build_command(
            None,
            {
                "memory_mode": "manual",
                "memory_mb": 6144,
                "width": 1600,
                "height": 900,
                "username": "Steve",
            },
            None,
            str(fake_java.resolve()),
        )
    assert command == [str(fake_java.resolve()), "-version"]
    assert captured["version"] == "fabric-loader-0.19.4-1.20.1"
    assert captured["options"]["jvmArguments"] == ["-Xms512M", "-Xmx6144M"]
    assert captured["options"]["resolutionWidth"] == "1600"
    assert captured["options"]["resolutionHeight"] == "900"
    assert captured["options"]["username"] == "Steve"
    assert effective["memory_mb"] == 6144 and effective["width"] == 1600
    # The game version is pinned; it is never read from the request.
    assert effective["minecraft"] == "1.20.1" and effective["loader_version"] == "0.19.4"
    assert "window_title" not in effective

    # custom JVM arguments append after the managed heap flags
    with patch.object(launcher.spec, "_mcl", return_value=FakeMcl()):
        _, effective = launcher.build_command(
            None,
            {
                "memory_mode": "manual",
                "memory_mb": 4096,
                "width": 1280,
                "height": 720,
                "jvm_args": '-Dfoo="hello world" -XX:+UseG1GC',
                "username": "Steve",
            },
            None,
            str(fake_java.resolve()),
        )
    assert captured["options"]["jvmArguments"] == [
        "-Xms512M",
        "-Xmx4096M",
        "-Dfoo=hello world",
        "-XX:+UseG1GC",
    ]
    assert effective["jvm_args"] == ["-Dfoo=hello world", "-XX:+UseG1GC"]

    # auto mode follows the recommendation
    with patch.object(launcher.spec, "_mcl", return_value=FakeMcl()):
        _, effective = launcher.build_command(
            None,
            {
                "memory_mode": "auto",
                "memory_mb": 1024,
                "width": 1280,
                "height": 720,
                "username": "Steve",
            },
            None,
            str(fake_java.resolve()),
        )
    assert effective["memory_mb"] != 1024

    # --- runtime install ----------------------------------------------------
    with patch("atlas.launch.downloads.download_runtime", return_value=lambda: None) as installer:
        task = launcher.InstallTask()
        snap = launcher.install_runtime(task)
    assert snap["status"] == "success" and snap["percent"] == 100, snap
    installer.assert_called_once_with(minecraft, task)
    with patch("atlas.launch.downloads.download_runtime", side_effect=RuntimeError("network down")):
        failed = launcher.install_runtime(launcher.InstallTask())
    assert failed["status"] == "failed" and "network down" in failed["error"]

    # the install endpoints expose the task and refuse concurrent starts
    info = alice.get("/api/launch/install").json()
    assert info["task"]["status"] in ("idle", "success", "failed")
    assert info["state"]["launchable"] is True
    assert "install" in alice.get("/api/launch/status").json()
    with patch.object(launcher.INSTALL, "start", return_value=False):
        assert alice.post("/api/launch/install").status_code == 409

    # --- process control ----------------------------------------------------
    class FakeProcess:
        pid = 4242

        def __init__(self):
            self.exit_code = None

        def poll(self):
            return self.exit_code

        def terminate(self):
            self.exit_code = 0

        def wait(self, timeout=None):
            self.exit_code = 0
            return 0

        def kill(self):
            self.exit_code = -9

    fake_process = FakeProcess()
    with patch.object(launcher.routes.subprocess, "Popen", return_value=fake_process) as popen, patch.object(
        launcher.spec, "_mcl", return_value=FakeMcl()
    ):
        import io

        from atlas.launch import mods_sync
        from tests.support.installed import mod_jar, test_fabric
        with (patch.object(launcher.java, "_java_release", side_effect=fake_release),
              patch.object(mods_sync, "fabric_release", test_fabric),
              patch.object(mods_sync, "verify_downloads"),
              patch.object(mods_sync, "_open_download", return_value=io.BytesIO(mod_jar("fabric-api")))):
            with patch.object(mods_sync, "_open_download", side_effect=OSError("offline")):
                denied = alice.post("/api/launch/start", json={})
                assert denied.status_code == 409 and "Fabric API" in denied.text
                popen.assert_not_called()
            started = alice.post("/api/launch/start", json={})
    assert started.status_code == 200, started.text
    assert (minecraft / test_fabric()["file"]["path"]).read_bytes() == mod_jar("fabric-api")
    assert (minecraft / "mods" / "demo-0.jar").is_file()
    body = started.json()
    assert body["game"]["pid"] == 4242
    assert body["game"]["running"] is True
    assert body["game"]["settings"]["memory_mb"] == memory
    assert body["game"]["settings"]["jvm_args"] == [
        "-XX:+UseG1GC",
        "-XX:MaxGCPauseMillis=50",
        "-Ddemo.name=Block Atlas",
    ]
    assert "window_title" not in body["game"]["settings"]
    command = popen.call_args[0][0]
    assert command

    state = alice.get("/api/launch/status").json()
    assert state["running"] is True and state["game"]["pid"] == 4242

    # a second launch is refused while the first is alive
    assert alice.post("/api/launch/start", json={}).status_code == 409
    # and installing is refused while a game is running
    assert alice.post("/api/launch/install").status_code == 409

    # the launcher log file exists and carries the resolved settings
    log = alice.get("/api/launch/logs?lines=50").json()
    assert log["path"].endswith(".log")
    assert f"memory={memory}MB" in log["text"]
    assert "window=1920x1080" in log["text"]
    assert (
        'jvm_args=-XX:+UseG1GC -XX:MaxGCPauseMillis=50 "-Ddemo.name=Block Atlas"'
        in log["text"]
    )
    assert log["reset"] is True
    log_file = Path(log["path"])
    assert log["offset"] == log_file.stat().st_size

    def append_log(chunk: bytes):
        with open(log_file, "ab") as handle:
            handle.write(chunk)

    # the cursor appends instead of re-reading the tail
    append_log(b"late-line\n")
    more = alice.get(f"/api/launch/logs?offset={log['offset']}").json()
    assert more["reset"] is False
    assert more["text"] == "late-line\n"
    assert more["offset"] == log_file.stat().st_size

    # polling again with the fresh cursor yields nothing new
    again = alice.get(f"/api/launch/logs?offset={more['offset']}").json()
    assert again["text"] == "" and again["offset"] == more["offset"]

    # a partial trailing line is not emitted until it is complete
    append_log(b"half")
    partial = alice.get(f"/api/launch/logs?offset={again['offset']}").json()
    assert partial["text"] == "" and partial["offset"] == again["offset"]
    tail = alice.get("/api/launch/logs?lines=1").json()
    assert tail["text"] == "late-line" and tail["offset"] == again["offset"]
    assert tail["first_line"] == log["line_count"] + 1
    append_log(b"-done\n")
    finished = alice.get(f"/api/launch/logs?offset={partial['offset']}").json()
    assert finished["text"] == "half-done\n"

    # A new line may arrive while selecting. A substituted file or changed
    # selection must not become a valid reference.
    endpoint = "/api/launch/logs/selection"
    excerpt = {
        "numbers": [1, tail["first_line"]],
        "source": log_file.name,
        "digest": hashlib.sha256(b"=== BlockAtlas launch ===\nlate-line").hexdigest(),
    }
    selected = alice.post(endpoint, json=excerpt)
    assert selected.status_code == 200 and selected.json()["lines"] == 2, selected.text
    assert "late-line" not in selected.text
    for mismatch in ({"digest": "0" * 64}, {"source": "other.log"}, {"numbers": [999999]}):
        assert alice.post(endpoint, json={**excerpt, **mismatch}).status_code == 409
    assert alice.post(endpoint, json={**excerpt, "numbers": list(range(1, 82))}).status_code == 422
    assert TestClient(app).post(endpoint, json=excerpt).status_code == 401

    stopped = alice.post("/api/launch/stop")
    assert stopped.status_code == 200 and stopped.json()["ok"] is True
    assert fake_process.exit_code == 0
    assert alice.post("/api/launch/stop").json()["ok"] is False

    # --- AI log analysis stream --------------------------------------------
    sample = (
        "=== BlockAtlas launch ===\n"
        'command=C:\\jdk\\bin\\java.exe --accessToken "" --username Steve\n'
        "[10:00:00] [main/WARN]: Mod resolution failed\n"
        "[10:00:00] [main/INFO]: Immediate reason: [HARD_DEP_NO_CANDIDATE appleskin depends fabric-api]\n"
        "[10:00:00] [main/ERROR]: Incompatible mods found!\n"
    )
    uploaded = alice.post(
        "/api/launch/logs/analyze",
        files={"file": ("sample.log", sample.encode(), "text/plain")},
        data={"use_latest": "false"},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert "event: start" in uploaded.text and "event: done" in uploaded.text
    assert '"mode": "本地规则"' in uploaded.text
    assert '"severity": "fatal"' in uploaded.text

    # use_latest falls back to the newest launcher log
    latest = alice.post("/api/launch/logs/analyze", data={"use_latest": "true"})
    assert latest.status_code == 200, latest.text
    assert "event: result" in latest.text

    # neither a file nor use_latest is a 422
    assert alice.post("/api/launch/logs/analyze", data={"use_latest": "false"}).status_code == 422
    # another account cannot read the stream without a session
    assert TestClient(app).post("/api/launch/logs/analyze", data={"use_latest": "true"}).status_code == 401

    # the model path streams stages and the final result
    calls = []

    def fake_chat(cfg, payload, timeout=30):
        calls.append(payload)
        return json.dumps(
            {
                "severity": "fatal",
                "summary": "AppleSkin 缺少 fabric-api",
                "causes": [{"symptom": "HARD_DEP", "cause": "缺少前置", "evidence": "HARD_DEP_NO_CANDIDATE"}],
                "next_steps": ["安装 fabric-api"],
            }
        )

    fake_cfg = types.SimpleNamespace(enabled=True, model="fixture-model", url="", key="sk-secret", source="local")
    with patch.object(ai_settings, "player_config", return_value=fake_cfg), patch.object(
            ai_settings, "request_chat", side_effect=fake_chat):
        streamed = alice.post(
            "/api/launch/logs/analyze",
            files={"file": ("sample.log", sample.encode(), "text/plain")},
            data={"followup": "false"},
        )
    assert streamed.status_code == 200, streamed.text
    assert '"mode": "在线模型"' in streamed.text
    assert "event: stage" in streamed.text
    assert "AppleSkin 缺少 fabric-api" in streamed.text
    assert "sk-secret" not in streamed.text
    assert calls and "evidence" in calls[0]["messages"][1]["content"]
    # The payload is redacted: no username, no full command line.
    body = calls[0]["messages"][1]["content"]
    assert "Steve" not in body and "KnotClient" not in body

    # --- analyze by server-side path (AI section's native picker) -----------
    by_path = alice.post(
        "/api/launch/logs/analyze",
        data={"path": log["path"], "use_latest": "false"},
    )
    assert by_path.status_code == 200, by_path.text
    assert "event: result" in by_path.text
    # A path outside the logs folder that was never picked is refused.
    outside = Path(tmp) / "outside.log"
    outside.write_text(sample, encoding="utf-8")
    assert (
        alice.post("/api/launch/logs/analyze", data={"path": str(outside)}).status_code == 403
    )

    # --- failure auto-save: one file, overwritten on the next failure -------
    launcher.clear_failure()
    crash_log = Path(tmp) / "crash.log"
    crash_log.write_text("first failure", encoding="utf-8")
    first = launcher.record_failure(crash_log, 7, "boom")
    assert Path(first["path"]).is_file()
    assert Path(first["path"]).name == launcher.FAILURE_LOG_NAME
    assert Path(first["path"]).read_text("utf-8") == "first failure"

    crash_log.write_text("second failure", encoding="utf-8")
    second = launcher.record_failure(crash_log, 8, "boom again")
    assert second["path"] == first["path"], "only one auto-saved copy"
    assert Path(second["path"]).read_text("utf-8") == "second failure"

    # status exposes the record for the popup
    payload = alice.get("/api/launch/status").json()
    assert payload["failure"]["exit_code"] == 8
    assert payload["failure"]["path"] == second["path"]

    # A crashed process is detected and copied by the status endpoint.
    class DeadProcess:
        pid = 9999

        def poll(self):
            return 9

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 9

        def kill(self):
            pass

    launcher.clear_failure()
    dead = launcher.GameProcess(DeadProcess(), log_file, {})
    with launcher.GAMES._lock:
        launcher.GAMES._current = dead
    crashed = alice.get("/api/launch/status").json()
    assert crashed["failure"]["exit_code"] == 9, crashed
    assert Path(crashed["failure"]["path"]).is_file()
    with launcher.GAMES._lock:
        launcher.GAMES._current = None

    # --- export / pick / reveal --------------------------------------------
    # The default export name replaces the source timestamp with "now" so two
    # exports never collide, and keeps a stable label for the failure copy.
    stamped = launcher.export_filename(Path("blockatlas-launch-20261202-061337.log"))
    assert stamped.startswith("blockatlas-launch-"), stamped
    assert stamped != "blockatlas-launch-20261202-061337.log", stamped
    assert stamped.endswith(".log")
    assert Path(stamped).stem.rsplit("-", 1)[-1].isdigit(), stamped
    failure_name = launcher.export_filename(Path("blockatlas-launch-failure.log"))
    assert failure_name.startswith("blockatlas-launch-failure-"), failure_name
    assert launcher.export_filename(Path("custom.txt")).endswith(".txt")
    assert launcher.export_filename(Path("noext")).endswith(".log")

    # Disconnecting the browser cancels the worker without waiting for a UI
    # action or opening an actual window in the automated test suite.
    import asyncio

    async def disconnected():
        return True

    def waiting_picker(*, abort):
        assert abort.wait(timeout=3), "picker didn't receive cancellation"
        return ""

    fake_request = types.SimpleNamespace(is_disconnected=disconnected)
    assert asyncio.run(launcher.dialogs.choose_for_request(fake_request, waiting_picker)) == ""

    export_target = Path(tmp) / "exported" / "my-log.log"
    export_target.parent.mkdir(parents=True, exist_ok=True)
    seen = {}

    def fake_save(initial, filename, *, abort):
        seen["initial"] = str(initial)
        seen["filename"] = filename
        return str(export_target)

    with patch.object(launcher.dialogs, "choose_save_path", side_effect=fake_save):
        exported = alice.post("/api/launch/logs/export")
    assert exported.status_code == 200, exported.text
    assert exported.json()["ok"] is True
    assert seen["initial"] == str(Path(log["path"]).parent)
    # The timestamp is generated at call time, so compare shape rather than value.
    # ``current_log`` may resolve to the failure copy, whose label is kept.
    assert re.fullmatch(
        r"blockatlas-launch(?:-failure)?-\d{8}-\d{6}\.log", seen["filename"]
    ), seen["filename"]
    assert seen["filename"] != log_file.name
    assert export_target.read_text("utf-8") == Path(log["path"]).read_text("utf-8")

    with patch.object(launcher.dialogs, "choose_save_path", return_value=""):
        cancelled = alice.post("/api/launch/logs/export")
    assert cancelled.json() == {"ok": False, "cancelled": True}

    with patch.object(launcher.dialogs, "choose_open_path", return_value=log["path"]):
        picked = alice.post("/api/launch/logs/pick")
    assert picked.status_code == 200 and picked.json()["name"] == log_file.name
    # A file returned by the picker becomes analysable even outside logs/.
    with patch.object(launcher.dialogs, "choose_open_path", return_value=str(outside)):
        alice.post("/api/launch/logs/pick")
    picked_outside = alice.post("/api/launch/logs/analyze", data={"path": str(outside)})
    assert picked_outside.status_code == 200, picked_outside.text

    with patch.object(launcher.dialogs, "reveal_in_explorer") as reveal:
        shown = alice.post("/api/launch/logs/reveal", json={"path": second["path"]})
    assert shown.status_code == 200, shown.text
    reveal.assert_called_once()
    # A path outside the logs folder cannot be revealed.
    assert alice.post("/api/launch/logs/reveal", json={"path": str(outside)}).status_code == 403

    # --- missing runtime is reported, never faked --------------------------
    empty_root = Path(tmp) / "empty-mvp"
    with patch.object(launcher.spec, "minecraft_dir", return_value=empty_root / ".minecraft"):
        state = launcher.install_state()
        assert state["state"] == "not_installed" and state["launchable"] is False

    # --- non-loopback clients cannot start a game --------------------------
    with patch.dict(os.environ, {"ATLAS_ALLOW_REMOTE_LAUNCH": "0"}):
        remote = alice.post("/api/launch/start", json={})
        assert remote.status_code == 403, remote.text

    print(
        "PASS: Java scan + storage, memory recommendation, per-user settings, "
        "input validation, pinned-version command assembly, single-game lock, "
        "stop, logs, loopback-only launch, AI log analysis stream, path analysis, "
        "failure auto-save, export/pick/reveal, timestamped export name, assistant JVM allowlist."
    )
