"""Fabric metadata, generic selection rules and the original renamed-JAR regression."""

import hashlib
import io
import json
import zipfile

import pytest
from fastapi import HTTPException

from atlas.launch import mods_sync, spec
from atlas.packs.dependencies import metadata
from atlas.packs.dependencies.engine import analyze, errors
from atlas.packs.dependencies.solver import solve
from atlas.packs.dependencies.versions import matches
from atlas.resources.cache import ResourceCache


def archive(**fields):
    data = io.BytesIO()
    nested = fields.pop("nested", None)
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as jar:
        if nested:
            jar.writestr("libs/util.jar", nested)
            fields["jars"] = [{"file": "libs/util.jar"}]
        jar.writestr("fabric.mod.json", json.dumps(fields))
        jar.writestr("padding", bytes(400000), zipfile.ZIP_STORED)
    return data.getvalue()


@pytest.mark.parametrize(
    "version,expr,expected",
    [
        ("0.5.13+mc1.20.1", ["0.5.10", "0.5.11"], False),
        ("0.5.11+mc1.20.1", ["0.5.10", "0.5.11"], True),
        ("0.5.13+mc1.20.1", "0.5.x", True),
        ("0.4.9", "0.5.x", False),
        ("1.7.5", "<1.7.6", True),
        ("1.20.1", ">=1.20 <1.20.2-", True),
        ("1.0.0-beta.2", "<1.0.0-beta.10", True),
        ("0.5.3", "^0.4.1", True),
        ("1.2.3", "~1.1", False),
        ("custom", "*", True),
        ("custom", ">=1", None),
        ("1.2.3", "1.2.*", True),
        ("1.2.3", "1.2.4", False),
    ],
)
def test_predicates(version, expr, expected):
    assert matches(version, expr) is expected


def test_range_and_persistent_cache(monkeypatch, tmp_path):
    data = archive(id="core", version="1.2", depends={"other": "~2.1"})
    calls = []

    def fetch(url, a, b, size):
        calls.append((a, b))
        return data[a:b]

    monkeypatch.setattr(metadata, "fetch", fetch)
    entry = {
        "file": {
            "fileSize": len(data),
            "hashes": {"sha512": hashlib.sha512(data).hexdigest()},
            "downloads": ["https://cdn.modrinth.com/data/p/versions/v/anything.jar"],
        }
    }
    path = tmp_path / "cache.sqlite"
    assert metadata.probe(entry, ResourceCache(path))["id"] == "core"
    assert 0 < sum(b - a for a, b in calls) < len(data) // 2
    calls.clear()
    assert metadata.probe(entry, ResourceCache(path))["depends"] == {"other": "~2.1"}
    assert not calls
    monkeypatch.setattr(metadata, "fetch", lambda *args: b"short")
    assert metadata.probe(entry, ResourceCache()) is None


def test_launch_and_staged_files(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_MVP_ROOT", str(tmp_path))
    mods = spec.minecraft_dir() / "mods"
    mods.mkdir(parents=True)

    def put(name, **fields):
        (mods / name).write_bytes(archive(**fields))

    put("renamed.jar", id="iris", version="1.7.5", depends={"sodium": ["0.5.10", "0.5.11"]})
    put("other.jar", id="sodium", version="0.5.13+mc1.20.1", breaks={"iris": "<1.7.6"})
    with pytest.raises(ValueError, match="iris"):
        mods_sync.check_installed()
    put("renamed.jar", id="iris", version="1.7.6", depends={"sodium": ["0.5.x"]})
    mods_sync.check_installed()
    put("old.jar", id="iris", version="1.7.6")
    with pytest.raises(ValueError, match="重复"):
        mods_sync.check_installed()


def test_nested_alias_and_environment(tmp_path):
    data = archive(
        id="parent",
        version="1",
        depends={"alias": ">=2", "java": ">=17"},
        nested=archive(id="lib", version="2", provides=["alias"]),
    )
    path = tmp_path / "mod.jar"
    path.write_bytes(data)
    assert mods_sync.verify_jars([path], "17")["status"] == "ok"
    with pytest.raises(ValueError, match="java"):
        mods_sync.verify_jars([path], "16")
    report = analyze(
        {
            "a": {
                "fabric": {
                    "id": "a",
                    "version": "1",
                    "recommends": {"b": "*"},
                    "suggests": {"c": "*"},
                    "conflicts": {"minecraft": "*"},
                }
            }
        },
        ["a"],
    )
    assert not errors(report) and len(report["issues"]) == 3


def test_backtracking_and_locks():
    def pin(key, v, **rules):
        return {"slug": key, "id": key + v, "fabric": {"id": key, "version": v, **rules}}

    a = pin("alpha", "1", depends={"lib": ">=2", "extra": "*"})
    lib = pin("lib", "1")
    pool = {"lib": [pin("lib", "3"), pin("lib", "2")], "extra": [pin("extra", "1", breaks={"lib": ">=3"})]}
    original = {"alpha": a, "lib": lib}
    result = solve(original, lambda k: pool.get(k, []), fixed=["alpha"])
    assert result["lib"]["id"] == "lib2" and original["lib"] == lib
    with pytest.raises(HTTPException, match="锁定"):
        solve(original, lambda k: pool.get(k, []), locks=["lib"])


def test_staged_constraint_failure_preserves_existing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_MVP_ROOT", str(tmp_path))
    folder = spec.minecraft_dir() / "mods"
    folder.mkdir(parents=True)
    original = archive(id="previous", version="1")
    (folder / "original.jar").write_bytes(original)
    payloads = {
        "new": archive(id="new", version="1", depends={"lib": ">=3"}),
        "lib": archive(id="lib", version="2"),
    }
    entries = {}
    for key, payload in payloads.items():
        entries[key] = {
            "id": key,
            "file": {
                "path": f"mods/{key}.jar",
                "downloads": ["https://cdn.modrinth.com/" + key],
                "hashes": {"sha512": hashlib.sha512(payload).hexdigest()},
                "fileSize": len(payload),
            },
        }
    batch = mods_sync.Batch({"mods": entries})
    assert batch.preview()["validation"]["status"] == "pending"
    monkeypatch.setattr(mods_sync, "verify_downloads", lambda *args: None)
    result = batch.execute(mods_sync.SyncTask(), downloader=lambda url: payloads[url.split("/")[-1]])
    assert result["status"] == "failed" and ">=3" in result["error"]
    assert list(folder.iterdir()) == [folder / "original.jar"]
    assert (folder / "original.jar").read_bytes() == original
    assert not (folder.parent / mods_sync.BACKUPS).exists()


def test_project_name_differs_from_its_fabric_id():
    root = {
        "slug": "main",
        "id": "r",
        "fabric": {"id": "core", "version": "1", "depends": {"lib_id": ">=2"}},
        "required": ["modrinth-name"],
        "required_versions": {"modrinth-name": "old"},
    }
    dependency = {"slug": "modrinth-name", "id": "current", "fabric": {"id": "lib_id", "version": "2"}}
    result = solve({"main": root}, lambda key: [dependency] if key == "modrinth-name" else [])
    assert analyze(result, result)["status"] == "ok"
    report = analyze({"main": root, "modrinth-name": dict(dependency, fabric=None)}, result)
    assert report["status"] == "blocked" and "modrinth-name" in report["pending"]


def test_diamond_dependency_added_once():
    from atlas.packs.rules import prepare_selection

    mods = ["first", "second"]
    cat = {"first": {"required": ["common"]}, "second": {"required": ["common"]}, "common": {"id": "1"}}
    assert prepare_selection(mods, cat) == ["common"]
    assert mods == ["first", "second", "common"]


def test_conditional_breaks_overrides_blanket_listing():
    src = {"fabric": {"id": "aa", "version": "1", "breaks": {"bb": "<2"}}, "conflicts": ["bb"]}
    other = {"fabric": {"id": "bb", "version": "2"}}
    cat = {"aa": src, "bb": other}
    assert analyze(cat, cat)["status"] == "ok"
    other["fabric"]["version"] = "1"
    assert analyze(cat, cat)["status"] == "blocked"
