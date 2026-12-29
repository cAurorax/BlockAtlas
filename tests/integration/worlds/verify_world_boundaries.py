"""Offline checks for filesystem rollback and gateway publication."""

import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import HTTPException
from PIL import Image


def verify(root):
    from atlas.worlds.files import replace_world
    from atlas.worlds.gallery import ScreenshotGalleryService

    check = TestCase()
    live, previous = root / "live", root / "previous"
    live.mkdir()
    (live / "level.dat").write_bytes(b"original")
    with check.assertRaises(FileNotFoundError):
        replace_world(live, root / "missing", previous)
    assert (live / "level.dat").read_bytes() == b"original" and not previous.exists()

    stage = root / "new"
    stage.mkdir()
    rename = Path.rename
    for locked in ({live}, {stage}, {stage, previous}):
        def deny_locked(source, target):
            if source in locked:
                raise PermissionError("in use")
            return rename(source, target)

        with patch.object(Path, "rename", deny_locked), check.assertRaises(HTTPException) as error:
            replace_world(live, stage, previous)
        assert error.exception.status_code == 409 and "占用" in error.exception.detail
        if previous in locked:
            assert previous.name in error.exception.detail and not live.exists()
            previous.rename(live)
        assert (live / "level.dat").read_bytes() == b"original" and not previous.exists()

    (stage / "level.dat").write_bytes(b"restored")
    with patch("shutil.rmtree", side_effect=PermissionError), check.assertRaises(HTTPException) as error:
        replace_world(live, stage, previous)
    assert error.exception.status_code == 409 and "已恢复" in error.exception.detail
    assert (live / "level.dat").read_bytes() == b"restored"
    assert (previous / "level.dat").read_bytes() == b"original"

    uploads = root / "uploads"
    uploads.mkdir()
    db = Mock()
    db.connect.side_effect = RuntimeError("database unavailable")
    gallery = ScreenshotGalleryService(SimpleNamespace(state=SimpleNamespace(uploads=uploads)), db)
    locked = False
    staged = []

    @contextmanager
    def access():
        nonlocal locked
        locked = True
        try:
            yield
        finally:
            locked = False

    def remote(path, user):
        assert not locked and user == {"id": 1}
        assert path.name == "screenshot.png" and path.is_relative_to(root)
        staged.append(path)
        source.write_bytes(b"changed")
        assert path.read_bytes() == original
        raise ConnectionError("offline")

    with (
        patch("atlas.worlds.gallery.spec.minecraft_dir", return_value=root),
        patch("tempfile.tempdir", str(root)),
    ):
        source = gallery.folder / "private.jpg"
        Image.new("RGB", (8, 8)).save(source, format="PNG")
        original = source.read_bytes()
        with check.assertRaises(ConnectionError):
            gallery.publish(source.name, {"id": 1}, remote, access)
        assert not staged[0].parent.exists() and not list(uploads.iterdir())
        with check.assertRaises(HTTPException) as error:
            gallery.publish(source.name, {"id": 1}, remote, access)
        assert error.exception.status_code == 415 and len(staged) == 1
        Image.new("RGB", (8, 8)).save(source, format="PNG")
        db.connect.assert_not_called()
        with check.assertRaisesRegex(RuntimeError, "database unavailable"):
            gallery.publish(source.name, {"id": 1}, None, access)
        assert not list(uploads.iterdir())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
    print("PASS: world rollback, isolated screenshot publishing and failure cleanup")
