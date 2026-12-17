"""Run with python -m tests.integration.launch.verify_install_metadata. No network or real game directory."""
import hashlib
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

from atlas.launch import mods_sync
from tests.support.installed import mod_jar


def main(root):
    folder = root / "mods"
    folder.mkdir()
    (folder / "old.jar").write_bytes(b"old")
    blobs = {"dep":mod_jar("dep"),"a":mod_jar("aa",depends={"dep":">=1"}),"b":b"b"}
    (folder / "dep.jar").write_bytes(blobs["dep"])
    groups = {"mods": {}, "shaderpacks": {}}
    versions = []
    for key, kind, name, loader in [("dep", "mods", "dep.jar", "fabric"), ("a", "mods", "a.jar", "fabric"),
                                    ("b", "shaderpacks", "b.zip", "iris")]:
        url = f"https://cdn.modrinth.com/data/{key}/versions/{key}1/{name}"
        hashes = {"sha512": hashlib.sha512(blobs[key]).hexdigest()}
        groups[kind][key] = {"slug": key, "id": key + "1", "project_id": key,
                             "file": {"path": name, "downloads": [url], "hashes": hashes, "fileSize": len(blobs[key])}}
        if kind == "mods":
            groups[kind][key]["fabric"] = {"id":key,"version":"1"}
        if key != "dep":
            versions.append({"id": key + "1", "project_id": key, "version_type": "release",
                             "loaders": [loader], "game_versions": ["1.20.1"], "dependencies": [],
                             "files": [{"filename": name, "size": len(blobs[key]), "url": url, "hashes": hashes}]})
    dep = {"project_id": "dep", "version_id": "dep1", "dependency_type": "required"}
    versions[0]["dependencies"].append(dep)
    download = Mock(side_effect=lambda url: blobs[url.split("/")[4]])
    with patch.object(mods_sync.spec, "minecraft_dir", return_value=root), patch("urllib.request.urlopen") as api:
        batch = mods_sync.Batch(groups)
        batch.preview()
        api.assert_not_called()

        def execute():
            return batch.execute(mods_sync.SyncTask(), downloader=download)

        api.side_effect = TimeoutError()
        assert "联网" in execute()["error"]
        api.side_effect = None

        def respond(rows):
            api.return_value = io.BytesIO(json.dumps(rows).encode())
            return execute()

        assert respond(versions[:1])["status"] == "failed"
        with patch.dict(dep, version_id="other"):
            assert "依赖" in respond(versions)["error"]
        with patch.dict(dep, dependency_type="incompatible"):
            assert "不兼容" in respond(versions)["error"]
        with patch.dict(versions[1]["files"][0], hashes={}):
            assert "哈希" in respond(versions)["error"]
        download.assert_not_called()
        assert (folder / "old.jar").read_bytes() == b"old"
        assert not (root / mods_sync.BACKUPS).exists()
        api.reset_mock()
        result = respond(versions)
        assert result["status"] == "success", result
        assert json.loads(parse_qs(urlparse(api.call_args.args[0].full_url).query)["ids"][0]) == ["a1", "b1"]
        assert (folder / "a.jar").read_bytes() == blobs["a"]
        assert (root / "shaderpacks/b.zip").read_bytes() == b"b"
        assert mods_sync.Batch(groups).execute(mods_sync.SyncTask())["status"] == "success"
        api.assert_called_once()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
    print("Install metadata checks passed")
