"""Run with python -m atlas.tools.verify_logs; no FastAPI, no network, no game.

Covers the deterministic log pipeline (parsing, grouping, redaction, evidence
size budget, local rules, query whitelist) and the online path with a patched
transport.  The fake model client is injected, so this module never imports
``atlas.ai_settings``'s HTTP layer for real.
"""
import json
import os
import re
import sys
import types
from pathlib import Path
from unittest.mock import patch

from atlas import log_analysis as la

PNG_LIKE = b"\x89PNG"


def block(t, level, thread, message, *extra):
    lines = [f"[{t}] [{thread}/{level}]: {message}", *extra]
    return "\n".join(lines)


def fixture() -> str:
    return "\n".join(
        [
            "=== BlockAtlas launch ===",
            "time=2026-12-02T10:15:00+00:00",
            "version=fabric-loader-0.19.4-1.20.1",
            "username=Steve",
            "memory=4096MB (auto)",
            "window=1920x1080",
            r"java=C:\Users\Steve\AppData\Local\Programs\Eclipse Adoptium\jdk-17\bin\java.exe",
            r"command=C:\Users\Steve\jdk-17\bin\java.exe -Xmx4096M -cp C:\Users\Steve\.gradle\cache\a.jar net.fabricmc.loader.impl.launch.knot.KnotClient --username Steve",
            "",
            block("10:15:01", "INFO", "main", "Loading Minecraft 1.20.1 with Fabric Loader 0.19.4"),
            block("10:15:02", "INFO", "ForkJoinPool-1-worker-1", "加载资源包：原版"),
            block(
                "10:15:03",
                "ERROR",
                "main",
                "Mixin apply for mod sodium failed",
                "org.spongepowered.asm.mixin.transformer.throwables.InvalidMixinException: Mixin apply failed",
                "    at org.spongepowered.asm.mixin.transformer.MixinApplicatorStandard.apply(MixinApplicatorStandard.java:417)",
                "Caused by: java.lang.NoClassDefFoundError: net/minecraft/client/util/SodiumHooks",
                "    at java.base/java.lang.ClassLoader.loadClass(ClassLoader.java:520)",
                "... 12 more",
            ),
            block("10:15:04", "WARN", "Render thread", "GLFW error 65542: WGL: The driver does not appear to support OpenGL"),
            block("10:15:05", "ERROR", "main", "Mixin apply for mod sodium failed"),
            block("10:15:06", "INFO", "main", "Stopping!"),
            "",
        ]
    )


def check_parse():
    text = fixture()
    parsed = la.parse(text)
    assert parsed.header["version"] == "fabric-loader-0.19.4-1.20.1"
    assert parsed.header["memory"] == "4096MB (auto)"
    assert parsed.levels.get("ERROR") == 2, parsed.levels
    assert parsed.levels.get("WARN") == 1
    assert parsed.line_count > 10

    # Continuation lines stay attached to their record.
    errors = [b for b in parsed.blocks if b.level == "ERROR"]
    assert len(errors) == 2
    assert any("Caused by: java.lang.NoClassDefFoundError" in line for line in errors[0].lines)
    assert any(line.strip().startswith("... 12 more") for line in errors[0].lines)

    # CRLF and ANSI are normalised.
    messy = la.parse("\x1b[31m[12:00:00] [main/ERROR]: boom\x1b[0m\r\n    at x.Y\r\n")
    assert messy.levels == {"ERROR": 1}
    assert "boom" in messy.blocks[0].message
    assert not any("\x1b" in line for line in messy.lines)

    # Multi-byte text survives.
    assert "加载资源包：原版" in "\n".join(parsed.lines)
    print("PASS parse: header, block continuation, ANSI/CRLF, unicode")


def check_group():
    parsed = la.parse(fixture())
    groups = la.group_errors(parsed)
    mixin = [g for g in groups if "Mixin apply" in g["signature"]]
    assert len(mixin) == 1, [g["signature"] for g in groups]
    assert mixin[0]["count"] == 2, mixin[0]
    assert mixin[0]["level"] == "ERROR"
    assert mixin[0]["first_line_no"] == 12
    assert mixin[0]["exception"].endswith("InvalidMixinException"), mixin[0]["exception"]
    assert any("NoClassDefFoundError" in line for line in mixin[0]["stack"])
    # Context comes from the neighbouring records.
    assert mixin[0]["context_before"] and "加载资源包" in mixin[0]["context_before"][-1]
    assert mixin[0]["context_after"] and "GLFW error" in mixin[0]["context_after"][-1]

    # FATAL sorts before ERROR before WARN.
    ranks = [g["level"] for g in groups]
    assert ranks == sorted(ranks, key=lambda lv: {"FATAL": 0, "ERROR": 1, "WARN": 2}.get(lv, 9))
    print("PASS group: signature merge, stack, context, ordering")


def check_redaction():
    evidence = la.build_evidence(fixture(), path=r"C:\Users\Steve\x.log")
    blob = json.dumps(evidence, ensure_ascii=False)
    assert "Steve" not in blob, "username must not leak"
    assert "-cp C:" not in blob and "KnotClient --username" not in blob, "command line must not leak"
    assert "C:\\Users\\Steve" not in blob and "C:/Users/Steve" not in blob
    assert evidence["meta"]["username"] == "<player>"
    assert re.search(r"<home>|java\.exe", blob), "java filename should remain useful"
    assert "<player>" in blob
    assert evidence["meta"]["minecraft"] == "1.20.1"
    assert evidence["meta"]["loader"] == "fabric"
    assert evidence["meta"]["loader_version"] == "0.19.4"
    assert evidence["meta"]["memory_mb"] == 4096
    assert evidence["meta"]["memory_mode"] == "auto"
    assert evidence["meta"]["window"] == "1920x1080"
    print("PASS redaction: no username, no command line, no home paths")


def check_budget():
    # Build a log that is far larger than the budget.  Every record needs a
    # distinct non-numeric signature, otherwise signature normalisation merges
    # them into one group on purpose.
    words = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
    parts = ["=== BlockAtlas launch ===", "version=fabric-loader-0.19.4-1.20.1", ""]
    for index in range(400):
        tag = words[index % len(words)] + "-" + "".join(words[(index // len(words) + shift) % len(words)][:2] for shift in (0, 1, 2))
        parts.append(
            block(
                "10:00:00",
                "ERROR",
                "main",
                f"Failure in component {tag}",
                f"java.lang.IllegalStateException: failure-{tag}",
                "    at a.b.C.method(C.java:1)",
            )
        )
        parts.append(block("10:00:00", "INFO", "main", f"padding line {index} " + "x" * 120))
    text = "\n".join(parts)
    evidence = la.build_evidence(text, max_bytes=16384, max_groups=12, tail_lines=60)
    payload = len(json.dumps(evidence, ensure_ascii=False).encode("utf-8"))
    assert payload <= 16384, payload
    assert evidence["meta"]["truncated"] is True
    assert len(evidence["errors"]) <= 12
    assert evidence["tail"]
    # Even an extreme budget stays under the cap.
    tiny = la.build_evidence(text, max_bytes=3000, max_groups=40, tail_lines=200)
    assert len(json.dumps(tiny, ensure_ascii=False).encode("utf-8")) <= 3000
    print(f"PASS budget: {payload} bytes <= 16384, truncated flagged")


def check_local_rules():
    def diagnose(text, exit_code=None):
        return la.local_diagnosis(
            la.build_evidence(text, exit_code=exit_code, max_bytes=40000, tail_lines=200)
        )

    mixin = diagnose(fixture())
    assert mixin["mode"] == "本地规则"
    assert mixin["severity"] == "fatal", mixin
    assert any("Mixin" in c["symptom"] for c in mixin["causes"]), mixin["causes"]
    assert any("Mixin" in step or "Mod" in step for step in mixin["next_steps"])
    assert mixin["causes"][0]["evidence"]

    java = diagnose(
        "=== BlockAtlas launch ===\n"
        + block("10:00:00", "ERROR", "main", "java.lang.UnsupportedClassVersionError: "
                "net/fabricmc/loader/impl/launch/knot/KnotClient has been compiled by a more recent "
                "version of the Java Runtime (class file version 61.0)")
        + "\n"
    )
    assert any("Java 版本" in c["symptom"] for c in java["causes"]), java["causes"]

    oom = diagnose(
        "=== BlockAtlas launch ===\n"
        + block("10:00:00", "ERROR", "main", "java.lang.OutOfMemoryError: Java heap space")
        + "\n"
    )
    assert any("内存" in c["symptom"] for c in oom["causes"]), oom["causes"]

    exit_code = diagnose(
        "=== BlockAtlas launch ===\n" + block("10:00:00", "INFO", "main", "Stopping!") + "\n",
        exit_code=-1073741819,
    )
    assert any("0xC0000005" in c["symptom"] for c in exit_code["causes"]), exit_code["causes"]
    assert exit_code["severity"] == "fatal"

    clean = diagnose(
        "=== BlockAtlas launch ===\n"
        + block("10:00:00", "INFO", "main", "Loaded 42 mods")
        + "\n"
        + block("10:00:01", "INFO", "main", "Stopping!")
        + "\n",
        exit_code=0,
    )
    assert clean["severity"] == "ok", clean

    warn_only = diagnose("=== BlockAtlas launch ===\n" + block("10:00:00", "WARN", "main", "slow chunk") + "\n")
    assert warn_only["severity"] == "warning", warn_only["severity"]
    unknown = diagnose("=== BlockAtlas launch ===\n" + block("10:00:00", "ERROR", "main", "mystery") + "\n")
    assert unknown["severity"] == "error", unknown["severity"]
    crash_exit = diagnose(
        "=== BlockAtlas launch ===\n" + block("10:00:00", "INFO", "main", "Stopping!") + "\n",
        exit_code=1,
    )
    assert crash_exit["severity"] == "error", crash_exit["severity"]

    # Offline-mode authentication failures are expected, not failures.
    offline = diagnose(
        "=== BlockAtlas launch ===\n"
        "command=C:\\jdk\\bin\\java.exe --accessToken \"\" --username Steve\n"
        + block(
            "10:00:00",
            "ERROR",
            "Render thread",
            "Failed to verify authentication",
            "com.mojang.authlib.exceptions.InvalidCredentialsException: Status: 401",
        )
        + "\n"
        + block("10:00:01", "WARN", "Render thread", "Missing sound for event: x")
        + "\n"
    )
    assert offline["severity"] == "ok", offline
    assert offline["benign"], offline
    print("PASS local rules: mixin, java, OOM, exit code, clean run, warn-only, unknown error, offline auth")


def check_queries():
    parsed = la.parse(fixture())
    good = la.run_queries(
        [
            {"type": "grep", "pattern": "sodium", "level": "ERROR", "limit": 10},
            {"type": "read", "from_line": 3, "to_line": 6},
        ],
        parsed,
    )
    assert len(good["results"]) == 2
    assert good["rejected"] == []
    hits = good["results"][0]["lines"]
    assert hits and all("sodium" in line["text"].lower() for line in hits)
    assert good["results"][1]["lines"][0]["n"] == 3

    bad = la.run_queries(
        [
            {"type": "grep", "pattern": "x" * 200},
            {"type": "read", "from_line": 1, "to_line": 99999},
            {"type": "shell", "pattern": "rm -rf /"},
            {"type": "grep", "pattern": "ok", "level": "NOTALEVEL"},
            "not-a-dict",
        ],
        parsed,
    )
    assert bad["results"] == []
    assert len(bad["rejected"]) == 5, bad["rejected"]

    # A model-supplied regex must be treated literally, not executed.
    literal = la.run_queries([{"type": "grep", "pattern": ".*"}], parsed)
    assert literal["results"][0]["lines"] == []

    oversized = la.run_queries(
        [{"type": "read", "from_line": 1, "to_line": 81}], parsed
    )
    assert oversized["rejected"], "81-line read must be rejected"
    print("PASS queries: whitelist, literal grep, bounds, rejection reasons")


def check_offline_filter():
    """The model's own offline-mode noise is dropped deterministically."""
    text = (
        "=== BlockAtlas launch ===\n"
        'command=C:\\jdk\\bin\\java.exe --accessToken "" --username Steve\n'
        + block("10:00:00", "ERROR", "Render thread", "Failed to verify authentication")
        + "\n"
    )
    evidence = la.build_evidence(text)
    assert evidence["meta"]["offline_mode"] is True, evidence["meta"]

    result = {
        "severity": "error",
        "summary": "认证失败导致启动异常",
        "causes": [
            {
                "symptom": "认证失败",
                "cause": "令牌无效",
                "evidence": "com.mojang.authlib.exceptions.InvalidCredentialsException: Status: 401",
            },
            {
                "symptom": "真正的 Mod 问题",
                "cause": "缺少 fabric-api",
                "evidence": "HARD_DEP_NO_CANDIDATE appleskin",
            },
        ],
        "next_steps": ["重新登录"],
    }
    original = [dict(item) for item in result["causes"]]

    # Without the offline flag nothing is filtered.
    untouched = la.drop_benign_causes(
        {"severity": "error", "causes": [dict(item) for item in original]},
        {"meta": {"offline_mode": False}},
    )
    assert len(untouched["causes"]) == 2
    assert "benign_filtered" not in untouched

    cleaned = la.drop_benign_causes(result, evidence)
    assert cleaned["benign_filtered"] == 1
    assert len(cleaned["causes"]) == 1
    assert "Mod 问题" in cleaned["causes"][0]["symptom"]

    # Filtering every cause downgrades an otherwise "error" verdict.
    only_benign = la.drop_benign_causes(
        {"severity": "error", "causes": [dict(original[0])]}, evidence
    )
    assert only_benign["causes"] == [] and only_benign["severity"] == "ok"
    print("PASS offline filter: drops auth noise, keeps real causes, no-op when online")


def fake_config():
    return types.SimpleNamespace(
        model="fixture-model",
        url="https://api.deepseek.com/chat/completions",
        key="sk-secret-key-value",
        enabled=True,
        source="local",
    )


def check_analyze_single():
    evidence = la.build_evidence(fixture())
    calls = []

    def transport(cfg, payload, timeout=30):
        calls.append(payload)
        assert "sk-secret-key-value" not in json.dumps(payload)
        return json.dumps(
            {
                "severity": "fatal",
                "summary": "Sodium 的 Mixin 注入失败，导致启动中断。",
                "causes": [
                    {
                        "symptom": "Mixin apply failed",
                        "cause": "Sodium 与当前 Fabric 版本不匹配",
                        "evidence": "InvalidMixinException: Mixin apply failed",
                    }
                ],
                "next_steps": ["移除 Sodium 后重试", "确认 Mod 为 1.20.1 版本"],
                "need_more": False,
                "queries": [],
            }
        )

    result = la.analyze(evidence, fake_config(), chat=transport, timeout=5)
    assert result["mode"] == "在线模型"
    assert result["severity"] == "fatal"
    assert result["partial"] is False
    assert len(result["causes"]) == 1
    assert result["followup"] is None
    assert len(calls) == 1
    assert "evidence" in calls[0]["messages"][1]["content"]
    assert result["model"] == "fixture-model"
    print("PASS analyze: single round, schema normalised, key not in payload")


def check_analyze_followup():
    evidence = la.build_evidence(fixture())
    parsed = la.parse(fixture())
    calls = []

    def transport(cfg, payload, timeout=30):
        calls.append(json.loads(payload["messages"][1]["content"]))
        if len(calls) == 1:
            return json.dumps(
                {
                    "severity": "error",
                    "summary": "疑似 Mixin 冲突",
                    "causes": [],
                    "next_steps": [],
                    "need_more": True,
                    "queries": [
                        {"type": "grep", "pattern": "Caused by", "limit": 5},
                        {"type": "read", "from_line": 10, "to_line": 14},
                    ],
                }
            )
        # The second request must carry the executed query results.
        assert "query_results" in calls[-1]
        assert calls[-1]["query_results"]
        return json.dumps(
            {
                "severity": "fatal",
                "summary": "NoClassDefFoundError 证实 Sodium 引用了缺失的类。",
                "causes": [
                    {
                        "symptom": "NoClassDefFoundError",
                        "cause": "Sodium 与游戏版本不匹配",
                        "evidence": "Caused by: java.lang.NoClassDefFoundError",
                    }
                ],
                "next_steps": ["移除 Sodium"],
            }
        )

    stages = []
    result = la.analyze(
        evidence,
        fake_config(),
        chat=transport,
        parsed=parsed,
        allow_followup=True,
        timeout=5,
        progress=lambda stage, payload=None: stages.append(stage),
    )
    assert len(calls) == 2, len(calls)
    assert result["severity"] == "fatal"
    assert result["partial"] is False
    assert result["followup"]["results"], result["followup"]
    assert result["followup"]["queries"]
    assert stages == ["round1", "queries", "round2"], stages
    print("PASS followup: second round carries query results")


def check_analyze_fallback():
    evidence = la.build_evidence(fixture())
    parsed = la.parse(fixture())
    calls = []

    def transport(cfg, payload, timeout=30):
        calls.append(1)
        if len(calls) == 1:
            return json.dumps(
                {
                    "severity": "error",
                    "summary": "第一轮结论",
                    "causes": [],
                    "next_steps": [],
                    "need_more": True,
                    "queries": [{"type": "grep", "pattern": "Mixin", "limit": 3}],
                }
            )
        return "not json at all"

    result = la.analyze(evidence, fake_config(), chat=transport, parsed=parsed, timeout=5)
    assert result["summary"] == "第一轮结论"
    assert result["partial"] is True
    assert result["followup"]["results"]
    print("PASS fallback: bad second round keeps first answer with partial=True")


def check_analyze_rejects_bad_json():
    evidence = la.build_evidence(fixture())

    def transport(cfg, payload, timeout=30):
        return json.dumps({"severity": "fatal", "causes": []})  # no summary

    try:
        la.analyze(evidence, fake_config(), chat=transport, timeout=5)
    except ValueError as exc:
        assert "日志分析结果" in str(exc)
    else:
        raise AssertionError("missing summary must raise")
    print("PASS analyze: invalid model JSON rejected")


def check_disabled_model():
    try:
        la.analyze(
            {},
            types.SimpleNamespace(enabled=False, model="", key="", url=""),
            chat=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not call")),
            timeout=1,
        )
    except RuntimeError as exc:
        assert "文本模型" in str(exc)
    else:
        raise AssertionError("disabled config must raise")
    print("PASS analyze: disabled model never calls the provider")


def check_log_discovery(tmp: Path):
    logs = tmp / ".minecraft" / "logs"
    logs.mkdir(parents=True)
    first = logs / "blockatlas-launch-20261201-100000.log"
    second = logs / "blockatlas-launch-20261202-100000.log"
    first.write_text(fixture(), encoding="utf-8")
    second.write_text(fixture(), encoding="utf-8")
    os.utime(first, (1_700_000_000, 1_700_000_000))
    os.utime(second, (1_700_100_000, 1_700_100_000))
    rows = la.list_logs(tmp)
    assert [Path(row["path"]).name for row in rows] == [second.name, first.name], rows
    assert la.latest_log(tmp) == str(second)
    assert la.list_logs(tmp / "missing") == []
    assert la.latest_log(tmp / "missing") == ""
    print("PASS discovery: newest first, missing folder is empty")


def check_tui(tmp: Path):
    """Drive the console tool through its public entry point."""
    import io
    from contextlib import redirect_stdout

    from atlas.tools import log_tui

    logs = tmp / ".minecraft" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "blockatlas-launch-20261202-110000.log").write_text(fixture(), encoding="utf-8")

    # --list
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert log_tui.main(["--root", str(tmp), "--list"]) == 0
    assert "blockatlas-launch" in buf.getvalue()

    # --local text and JSON
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert log_tui.main(["--root", str(tmp), "--local", "--no-color"]) == 0
    assert "本地规则" in buf.getvalue()
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert log_tui.main(["--root", str(tmp), "--local", "--json"]) == 0
    payload = json.loads(buf.getvalue())
    assert payload["result"]["severity"] == "fatal"
    assert "Steve" not in json.dumps(payload, ensure_ascii=False)

    # --analyze needs a model; without one it must exit non-zero, not crash.
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stdout(io.StringIO()):
        code = log_tui.main(["--root", str(tmp), "--analyze", "--no-color"])
    assert code == 2, code

    # --demo writes a usable sample log and never needs a real install.
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert log_tui.main(["--root", str(tmp), "--demo"]) == 0
    demo = la.latest_log(tmp)
    assert demo and Path(demo).is_file()
    demo_text = la.read_log(demo)
    assert "Mixin apply for mod sodium failed" in demo_text
    assert str(tmp) in demo_text, "demo should embed real paths so redaction is visible"
    demo_evidence = la.build_evidence(demo_text, path=demo, root=tmp)
    assert str(tmp) not in json.dumps(demo_evidence, ensure_ascii=False)
    assert demo_evidence["meta"]["username"] == "<player>"

    # A missing log path is a clean exit, not a traceback.
    try:
        log_tui.main(["--log", str(tmp / "nope.log"), "--local", "--no-color"])
    except SystemExit as exc:
        assert "日志不存在" in str(exc)
    else:
        raise AssertionError("missing --log must exit")

    print("PASS tui: list, local text/json, missing model, missing path")


def main():
    tmp_root = Path(os.environ.get("ATLAS_MVP_ROOT") or "")
    check_parse()
    check_group()
    check_redaction()
    check_budget()
    check_local_rules()
    check_offline_filter()
    check_queries()
    check_analyze_single()
    check_analyze_followup()
    check_analyze_fallback()
    check_analyze_rejects_bad_json()
    check_disabled_model()

    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        check_log_discovery(Path(folder))
    with tempfile.TemporaryDirectory() as folder:
        check_tui(Path(folder))
    print(
        "PASS: parse, group, redaction, size budget, local rules, query whitelist, "
        "single-round analysis, followup round, fallback, invalid JSON, disabled model, "
        "log discovery, TUI entry points."
    )


if __name__ == "__main__":
    main()
