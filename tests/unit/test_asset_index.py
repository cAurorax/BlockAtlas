"""Exercise index publication without a launcher, task journal or network."""

import hashlib

import pytest

from atlas.launch.downloads.asset_index import prepare_asset_index


def manifest(content):
    return {"assets": "5", "assetIndex": {"sha1": hashlib.sha1(content).hexdigest()}}


def test_publish_only_after_confirmation(tmp_path):
    target = tmp_path / "assets/indexes/5.json"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old")
    publish = prepare_asset_index(tmp_path, manifest(b"new"), b"new")
    assert target.read_bytes() == b"old"
    assert not list(target.parent.glob("*.bak"))
    publish()
    publish()
    assert target.read_bytes() == b"new"
    (backup,) = target.parent.glob("*.bak")
    assert backup.read_bytes() == b"old"
    assert not list(target.parent.glob("*.part"))


def test_protect_conflicting_backup(tmp_path):
    target = tmp_path / "assets/indexes/5.json"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old")
    backup = target.with_name("5.json." + hashlib.sha1(b"old").hexdigest() + ".bak")
    backup.write_bytes(b"another copy")
    publish = prepare_asset_index(tmp_path, manifest(b"new"), b"new")
    with pytest.raises(ValueError, match="备份"):
        publish()
    assert target.read_bytes() == b"old"
    assert backup.read_bytes() == b"another copy"
    assert not list(target.parent.glob("*.part"))


def test_reject_unverified_index_and_non_numeric_names(tmp_path):
    for game in (manifest(b"expected"), {**manifest(b"wrong"), "assets": "../../saves"}):
        with pytest.raises(ValueError, match="清单校验失败"):
            prepare_asset_index(tmp_path, game, b"wrong")
    assert not (tmp_path / "assets").exists()
