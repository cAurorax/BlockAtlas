"""Isolated HTTP installation checks. No Minecraft download, native dialog or Java execution."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from fastapi.testclient import TestClient

from atlas.launch import dialogs, runtime, spec
from atlas.launch.downloads import manifest, sources
from atlas.launch.downloads.asset_index import prepare_asset_index


def encode(obj):
    return json.dumps(obj).encode()


def sha(data):
    return hashlib.sha1(data).hexdigest()


def check():
    from scripts.seed import app, seed

    seed()
    client = TestClient(app, client=("127.0.0.1", 1234))
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success
    url = "/api/launch/install"
    old_root = spec.root_dir()
    version = spec.MINECRAFT_VERSION
    new_root = old_root.parent / "我的游戏"
    mc = new_root / ".minecraft"
    client_jar = mc / "versions" / version / f"{version}.jar"
    original = old_root / ".minecraft" / "saves" / "world" / "level.dat"
    assert not spec.minecraft_dir().exists()
    assert not client.get("/api/launch/status").json()["state"]["launchable"]
    with patch.object(dialogs, "choose_open_path") as picker:
        assert client.post("/api/launch/logs/pick").status_code == 409
        picker.assert_not_called()
    for endpoint in ("mods", "shaderpacks", "saves"):
        assert client.post("/api/launch/folders/" + endpoint).status_code == 409
    assert not spec.minecraft_dir().exists()
    original.parent.mkdir(parents=True)
    original.write_bytes(b"save")
    with patch.object(dialogs, "choose_install_directory", return_value=""):
        assert client.post(url + "/pick").json()["cancelled"]
    with patch.object(dialogs, "choose_install_directory", return_value=str(new_root)):
        assert client.post(url + "/pick").json()["path"] == str(new_root)
    assert spec.root_dir() == old_root

    def switch(path):
        return client.put(url + "/directory", json={"path": str(path)})

    for bad in ("./relative", "//network/share", str(original)):
        assert switch(bad).status_code == 422
    assert switch(mc).json()["state"]["minecraft_dir"] == str(mc)
    assert spec.root_dir() == new_root
    with patch("atlas.launch.mods_sync.sync_plan", side_effect=AssertionError("scanned without a game")):
        settings = client.get("/api/launch/settings").json()
        assert settings["state"]["install_dir"] == str(new_root)
        assert settings["mods"]["installed"] == 0 and not settings["mod_sync"]
    (mc / "versions" / spec.LAUNCH_VERSION).mkdir(parents=True)
    assert not runtime.install_state()["launchable"]
    assert client.post(url + "/pause").status_code == 409
    with patch.dict(os.environ, {"ATLAS_ALLOW_REMOTE_LAUNCH": "0"}):
        other = TestClient(app, client=("192.0.2.1", 1234))
        other.cookies.update(client.cookies)
        assert other.post(url + "/resume").status_code == 403

    # Exercise real manifest parsing, mirror selection and hashes against tiny
    # local objects. The fake server pauses mid-stream on the client jar.
    records, calls = {}, []
    mcl = spec._mcl()
    meta = "https://piston-meta.mojang.com"
    blob = "https://piston-data.mojang.com"
    fabric = "https://maven.fabricmc.net/"
    java_path = "bin/java.exe" if os.name == "nt" else "bin/java"
    platform = mcl.runtime._get_jvm_platform_string()
    component = "java-runtime-gamma"
    ready, unblock = Event(), Event()

    def file(link, data):
        records[link] = records[sources.mirror_url(link)] = data
        return {"url": link, "sha1": sha(data), "size": len(data)}

    asset = b"resource"
    asset_key = sha(asset)
    asset_desc = file(f"https://resources.download.minecraft.net/{asset_key[:2]}/{asset_key}", asset)
    asset_meta = {"objects": {"grass": {"hash": asset_key, "size": asset_desc["size"]}}}
    index = file(meta + "/assets.json", encode(asset_meta))
    jar = file(blob + "/client.jar", b"minecraft game binary")
    game = {
        "id": version, "type": "release", "javaVersion": {"component": component}, "assetIndex": index, "assets": "5",
        "downloads": {"client": jar}, "logging": {"client": {"file": {**file(blob + "/config", b"xml"), "id": "log.xml"}}},
        "libraries": [], "arguments": {"jvm": ["-cp", "${classpath}"], "game": []},
    }
    records[manifest.VERSIONS] = encode({"versions": [{**file(meta + "/game.json", encode(game)), "id": version}]})
    java = {"files": {java_path: {"type": "file", "executable": True, "downloads": {"raw": file(blob + "/java", b"java")}}}}
    records[mcl.runtime._JVM_MANIFEST_URL] = encode({platform: {component: [{"manifest": file(meta + "/java.json", encode(java))}]}})
    records[manifest.FABRIC] = encode({
        "id": spec.LAUNCH_VERSION, "inheritsFrom": version, "mainClass": "fake.Main",
        "libraries": [{"name": "demo:example:1", "url": fabric}],
    })
    library = file(fabric + "demo/example/1/example-1.jar", b"library")
    records[library["url"] + ".sha1"] = library["sha1"].encode()
    mirror_jar = sources.mirror_url(jar["url"])
    records[mirror_jar] = b"corrupted"

    class Response:
        def __init__(self, link):
            calls.append(link)
            self.content = records[link]
            self.link = link

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield self.content[:2]
            if self.link == mirror_jar:
                ready.set()
                assert unblock.wait(8)
            yield self.content[2:]

    def wait(condition):
        deadline = monotonic() + 10
        while monotonic() < deadline:
            task = client.get(url).json()["task"]
            if condition(task):
                return task
            sleep(.03)
        raise AssertionError(task)

    import io

    from atlas.launch import mods_sync
    from tests.support.installed import mod_jar, test_fabric

    with (patch.object(sources.requests.Session, "get", side_effect=lambda link, **kw: Response(link)),
          patch.object(mods_sync, "fabric_release", test_fabric),
          patch.object(mods_sync, "verify_downloads"),
          patch.object(mods_sync, "_open_download", return_value=io.BytesIO(mod_jar("fabric-api")))):
        assert client.post(url).status_code == 202
        assert ready.wait(5), runtime.INSTALL.snapshot()
        wait(lambda task: task["total"] - task["current"] == jar["size"] and 0 < task["percent"] < 100)
        assert client.post(url + "/pause").json()["task"]["status"] == "paused"
        paused = client.get("/api/launch/status").json()["install"]
        assert client.get(url).json()["task"] == paused
        assert client.post(url).status_code == switch(old_root).status_code == 409
        assert client.post(url + "/resume").json()["task"]["status"] == "running"
        assert client.post(url + "/pause").status_code == 200
        assert client.post(url + "/cancel").is_success
        unblock.set()
        wait(lambda task: task["status"] == "cancelled")
        assert not client_jar.exists() and not list(mc.rglob("*.part"))
        assert not runtime.install_state()["launchable"]
        assert client.post(url).status_code == 202
        final = wait(lambda task: task["status"] not in runtime.INSTALL.ACTIVE)
        assert final["status"] == "success" and final["percent"] == 100, final
        assert final["current"] == final["total"] > len(asset)
        assert calls.index(mirror_jar) < calls.index(jar["url"])
        assert calls.count(sources.mirror_url(asset_desc["url"])) == 1
        assert client_jar.read_bytes() == records[jar["url"]]
        assert (mc / test_fabric()["file"]["path"]).read_bytes() == mod_jar("fabric-api")
        assert runtime.install_state()["launchable"]
        assert client.get("/api/launch/java/recommended").json()["exists"]
        command = mcl.command.get_minecraft_command(spec.LAUNCH_VERSION, mc, {"username": "tester", "uuid": "", "token": ""})
        assert str(client_jar) in command[command.index("-cp") + 1]

        # Mojang revises assets in place without changing the numeric index ID.
        local_index = mc / "assets/indexes/5.json"
        previous = local_index.read_bytes()
        replacement = b"new resource"
        digest = sha(replacement)
        link = f"https://resources.download.minecraft.net/{digest[:2]}/{digest}"
        new_index = encode({"objects": {"grass": {"hash": digest, "size": len(replacement)}}})
        game["assetIndex"] = file(meta + "/new-index.json", new_index)
        records[manifest.VERSIONS] = encode({"versions": [{**file(meta + "/game.json", encode(game)), "id": version}]})
        file(link, b"bad asset")
        assert client.post(url).status_code == 202
        failed = wait(lambda task: task["status"] not in runtime.INSTALL.ACTIVE)
        assert failed["status"] == "failed" and "下载或校验失败" in failed["error"], failed
        assert local_index.read_bytes() == previous and not list(local_index.parent.glob("*.bak"))
        file(link, replacement)
        assert client.post(url).status_code == 202
        updated = wait(lambda task: task["status"] not in runtime.INSTALL.ACTIVE)
        assert updated["status"] == "success" and updated["current"] == updated["total"], updated
        assert local_index.read_bytes() == new_index
        assert (mc / "assets/objects" / digest[:2] / digest).read_bytes() == replacement
        assert (mc / "assets/objects" / asset_key[:2] / asset_key).read_bytes() == asset
        backup, = local_index.parent.glob("5.json.*.bak")
        assert backup.read_bytes() == previous
        stamp = local_index.stat().st_mtime_ns
        assert client.post(url).status_code == 202
        assert wait(lambda task: task["status"] not in runtime.INSTALL.ACTIVE)["status"] == "success"
        assert local_index.stat().st_mtime_ns == stamp and not list(mc.rglob("*.part"))

        # A concurrent install must not lose its changes during publication.
        local_index.write_bytes(previous)
        publish = prepare_asset_index(mc, game, new_index)
        local_index.write_bytes(b"concurrent change")
        try:
            publish()
        except ValueError as exc:
            assert "已变化" in str(exc)
        else:
            raise AssertionError("concurrent index change was overwritten")
        assert local_index.read_bytes() == b"concurrent change" and not list(mc.rglob("*.part"))
        local_index.write_bytes(new_index)
        client_jar.write_bytes(b"player data")
        assert client.post(url).status_code == 202
        wait(lambda task: task["status"] == "failed")
        assert client_jar.read_bytes() == b"player data"
        assert switch("").json()["state"]["install_dir"] == str(old_root)
        assert original.read_bytes() == b"save"
    print("PASS verified mirror fallback, persistent path, byte progress, pause/resume/cancel, partial cache, launch classpath and directory safety.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ATLAS_DATA=str(Path(tmp) / "data"),
                                                       ATLAS_MVP_ROOT=str(Path(tmp) / "original")):
        check()
