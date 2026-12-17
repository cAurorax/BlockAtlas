"""Offline regressions for launch diagnosis. Run python -m tests.integration.launch.verify_graphics_logs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from atlas.launch import log_analysis as logs

GL_INFO = "[Render thread/INFO]: OpenGL version: 4.6"
GL_ERROR = "[Render thread/ERROR]: GLFW error 65542: WGL: The driver does not appear to support OpenGL"
MISMATCH = (
    "Mod 'Iris' (iris) 1.7.4 requires version 0.5.11 of mod 'Sodium' (sodium), "
    "but only the wrong version is present: 0.5.13!"
)


def check(root: Path):
    def build(text, exit_code=1, **kwargs):
        return logs.build_evidence(text, root=root, exit_code=exit_code, **kwargs)

    # Keep a specific version requirement even outside the first stack and last 60 lines.
    detail = (
        "username=ExampleUser\ncommand=java --private-argument\n"
        "[main/ERROR]: Incompatible mods found!\n"
        + "    at example.Wrapper.run(Wrapper.java:17)\n" * 30
        + f"    - {MISMATCH} ({root}/ExampleUser)\n"
        + "[main/INFO]: Shutting down\n" * 80 + GL_INFO
    )
    evidence = build(detail, max_bytes=3000, tail_lines=3)
    blob = json.dumps(evidence, ensure_ascii=False)
    assert len(blob.encode()) <= 3000 and "ExampleUser" not in blob and "private-argument" not in blob
    assert str(root) not in evidence["render_conflict"]["text"]
    result = logs.local_diagnosis(evidence)
    assert result["severity"] == "fatal" and "版本冲突" in result["summary"]
    assert MISMATCH in result["causes"][0]["evidence"]
    assert "驱动" not in str(result) and "Iris" in result["next_steps"][0] and "Sodium" in result["next_steps"][0]

    hard = "[main/INFO]: Reason: [HARD_DEP iris 1.7.4 {depends sodium @ [0.5.11]}]"
    assert build(hard + "\n" + GL_INFO)["render_conflict"]["kind"] == "constraint"
    assert build("[main/ERROR]: Iris 1.7.4 与 Sodium 0.5.13 版本不兼容")["render_conflict"]["kind"] == "version"
    deep = (
        "[main/ERROR]: Rendering failed\njava.lang.RuntimeException: startup\n"
        + "    at example.Wrapper.init(Wrapper.java:3)\n" * 24
        + "Caused by: java.lang.NoSuchMethodError: net.caffeinemc.mods.sodium.client.render.Pipeline.init()\n"
        + "    at net.irisshaders.iris.pipeline.Renderer.run(Renderer.java:5)\n"
        + "[main/INFO]: shutdown\n" * 80 + GL_INFO
    )
    linked = logs.local_diagnosis(build(deep))
    assert "Sodium" in linked["summary"] and "Iris" in linked["summary"]
    assert "可能" in linked["causes"][0]["cause"] and "驱动" not in str(linked)

    clean = build("[main/INFO]: Loaded Iris 1.7.6 and Sodium 0.5.13\n" + GL_INFO, exit_code=0)
    assert not logs.local_diagnosis(clean)["causes"]
    for text in (
        "[main/ERROR]: java.lang.NoSuchMethodError: me.jellysquid.mods.sodium.client.Renderer.run()\n"
        "    at me.jellysquid.mods.sodium.client.Renderer.main(Renderer.java:2)\n[main/INFO]: Loaded Iris",
        "[main/ERROR]: Mod Iris 1.7.4 requires Sodium 0.5.11, which is missing!",
        "[main/INFO]: Reason: [HARD_DEP iris 1.7 {depends minecraft @ [1.20]}, HARD_DEP sodium 0.5 {depends java @ [17]}]",
        "[main/INFO]: Changelog: Iris 1.7.4 was incompatible with Sodium 0.5.13",
        "[Render thread/INFO]: [CHAT] " + MISMATCH,
    ):
        unrelated = build(text + "\n" + GL_INFO)
        assert "render_conflict" not in unrelated and "驱动" not in str(logs.local_diagnosis(unrelated))
    assert "驱动" in str(logs.local_diagnosis(build(GL_ERROR))["next_steps"])
    single = logs.local_diagnosis(build("[main/ERROR]: java.lang.NoSuchMethodError: me.jellysquid.mods.sodium.Test.f()"))
    assert single["summary"] == "运行时接口不匹配"
    both = logs.local_diagnosis(build("[main/ERROR]: " + MISMATCH + "\n" + GL_ERROR))
    assert "版本冲突" in both["causes"][0]["symptom"] and "驱动" in str(both["causes"][1])

    # Exercise both rounds through injected transports. No external service is contacted.
    cfg = SimpleNamespace(enabled=True, model="test")
    calls = []

    def driver_only(cfg, payload, timeout):
        assert "render_conflict" in payload["messages"][0]["content"]
        assert MISMATCH in payload["messages"][1]["content"]
        calls.append(payload)
        return json.dumps({
            "severity": "error", "summary": "显卡驱动版本不兼容",
            "causes": [{"symptom": "图形初始化失败", "cause": "驱动不兼容"}],
            "next_steps": ["更新驱动"], "need_more": True,
            "queries": [{"type": "grep", "pattern": "OpenGL"}],
        })

    for followup in (False, True):
        reviewed = logs.analyze(evidence, cfg, chat=driver_only, parsed=logs.parse(detail),
                                root=root, allow_followup=followup)
        assert "本地规则复核" in reviewed["summary"] and "驱动" not in str(reviewed["next_steps"])
    assert len(calls) == 3
    answer = "Iris 和 Sodium 的版本不匹配"
    accurate = logs.analyze(evidence, cfg, chat=lambda *_a, **_kw: json.dumps({"summary": answer}))
    assert accurate["summary"] == answer


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
    print("PASS graphics log evidence, version and API diagnosis, OpenGL controls, simulated AI review.")
