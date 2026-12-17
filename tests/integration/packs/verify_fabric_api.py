"""Base-component repair is isolated from editable selections and other archives."""
import json
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from atlas.launch import mods_sync, spec
from tests.support.installed import mod_jar, test_fabric


def verify(root):
    pin = test_fabric()
    target = root / pin["file"]["path"]
    mods = target.parent
    mods.mkdir()
    unrelated = mods / "fabric-api-compat.jar"
    unrelated.write_bytes(mod_jar("compat"))
    payload = mod_jar("fabric-api")

    def check():
        mods_sync.ensure_fabric_api()
        assert unrelated.read_bytes() == mod_jar("compat")

    with (patch.object(spec, "minecraft_dir", return_value=root),
          patch.object(mods_sync, "fabric_release", test_fabric),
          patch.object(mods_sync, "verify_downloads") as verify_downloads,
          patch.object(mods_sync, "_open_download", side_effect=lambda url: BytesIO(payload)) as download):
        check()
        assert target.read_bytes() == payload
        check()
        renamed = mods / "custom.jar"
        target.rename(renamed)
        check()
        assert not target.exists()
        assert mods_sync.Batch({"mods": {"fabric-api": pin}}, remove_extra=True).plans["mods"]["synced_count"] == 1
        with zipfile.ZipFile(renamed, "w") as jar:
            jar.writestr("fabric.mod.json", json.dumps({"id":"fabric-api","version":"0.92.1+1.20.1"}))
        check()
        assert not target.exists()
        download.assert_called_once()
        verify_downloads.assert_called_once()
        renamed.unlink()
        target.write_bytes(b"damaged")
        with patch.object(mods_sync, "_open_download", return_value=BytesIO(b"partial")):
            try:
                check()
            except ValueError as exc:
                assert "校验失败" in str(exc)
            else:
                raise AssertionError("Published an unverified archive")
        assert target.read_bytes() == b"damaged"
        check()
        assert target.read_bytes() == payload
        backups = list((root / mods_sync.BACKUPS).glob("*/mods/*.jar"))
        assert len(backups) == 1 and backups[0].read_bytes() == b"damaged"
        assert not list(root.glob(".blockatlas-sync-*"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        verify(Path(folder))
    print("PASS Fabric API install, offline reuse, renamed files, repair, failure rollback and backup")
