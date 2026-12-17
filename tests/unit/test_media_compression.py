"""Upload and read the actual compressed bytes using an isolated community."""

import io
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image, features

from backend.main import create_app
from backend.media import compression
from tests.integration.community.verify_community import join


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "media-test")) as session:
        join(session, "mediauser")
        yield session


def upload(client, raw, name, expected):
    response = client.post("/api/media", files={"file": (name, raw)})
    assert response.status_code == 201, response.text
    saved = response.json()
    data = client.get(saved["url"])
    assert data.headers["content-type"] == expected
    assert len(data.content) == saved["size"] < len(raw) * 0.95
    partial = client.get(saved["url"], headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206 and partial.content == data.content[:100]
    print(name, len(raw), saved["size"])
    return data.content


@pytest.mark.skipif(not features.check("webp"), reason="requires WebP")
def test_transparent_image(client):
    original = Image.new("RGBA", (3000, 600), (30, 40, 50, 120))
    buf = io.BytesIO()
    original.save(buf, "PNG", compress_level=0)
    result = upload(client, buf.getvalue(), "large.png", "image/webp")
    with Image.open(io.BytesIO(result)) as image:
        assert image.size == (2560, 512)
        assert image.getpixel((0, 0))[3] == 120


def test_fallback(monkeypatch):
    raw = bytes(1024 * 1024)
    assert compression.compress(raw, "image/gif") is raw
    monkeypatch.setattr(compression.shutil, "which", lambda _: None)
    assert compression.compress(raw, "video/webm") is raw
    monkeypatch.setattr(compression, "_image", lambda _: raw[:-1])
    assert compression.compress(raw, "image/png") is raw


def test_animation_is_preserved():
    frames = [Image.new("RGB", (256, 256), color) for color in ("red", "blue")]
    buf = io.BytesIO()
    frames[0].save(buf, "PNG", save_all=True, append_images=frames[1:], compress_level=0)
    raw = buf.getvalue()
    assert len(raw) >= 128 * 1024
    assert compression.compress(raw, "image/png") is raw


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="requires FFmpeg")
def test_video_with_audio(client, tmp_path):
    path = tmp_path / "clip.mp4"
    compression._encode(
        [
            shutil.which("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=960x540:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "3",
            "-c:v",
            "mpeg4",
            "-q:v",
            "2",
            "-threads",
            "2",
            "-c:a",
            "aac",
        ],
        path,
        15,
    )
    result = upload(client, path.read_bytes(), "clip.mp4", "video/mp4")
    path.write_bytes(result)
    duration, tracks = compression._probe(shutil.which("ffprobe"), path, "mov")
    assert tracks == 1 and abs(duration - 3) < 0.15
    assert b"avc1" in result and result.index(b"moov") < result.index(b"mdat")
