"""Best-effort compression of validated community uploads before persistence."""

import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from threading import BoundedSemaphore

from PIL import Image, ImageOps, features

_IMAGES = BoundedSemaphore(2)
_VIDEOS = BoundedSemaphore(1)
_IMAGE_THRESHOLD = 128 * 1024
_VIDEO_THRESHOLD = 1024 * 1024


def _image(raw):
    if not features.check("webp"):
        return None
    with Image.open(io.BytesIO(raw)) as picture:
        if getattr(picture, "is_animated", False) or picture.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            return None
        if "transparency" in picture.info:
            picture = picture.convert("RGBA")
        picture.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
        picture = ImageOps.exif_transpose(picture)
        if picture.mode not in ("RGB", "RGBA"):
            picture = picture.convert("RGBA" if "A" in picture.mode else "RGB")
        output = io.BytesIO()
        picture.save(output, "WEBP", quality=87, method=4, icc_profile=picture.info.get("icc_profile", b""))
        return output.getvalue()


def _run(args, timeout, *, output=subprocess.PIPE):
    return subprocess.run(
        args,
        check=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def _probe(probe, path, demuxer):
    info = json.loads(
        _run(
            [
                probe,
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                demuxer,
                "-show_entries",
                "format=duration:stream=codec_type,width,height,color_transfer",
                "-of",
                "json",
                str(path),
            ],
            4,
        )
    )
    tracks = info["streams"]
    (video,) = [t for t in tracks if t["codec_type"] == "video"]
    audio = sum(t["codec_type"] == "audio" for t in tracks)
    if audio > 1 or len(tracks) != audio + 1 or video.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError("Unsupported tracks or HDR")
    if not 0 < video["width"] * video["height"] <= 4096 * 2160:
        raise ValueError("Unsupported frame size")
    return float(info["format"]["duration"]), audio


def _encode(args, path, timeout):
    # A seekable descriptor lets the MP4 muxer write headers without reopening a path.
    with path.open("wb") as stream:
        _run([*args, "-f", "mp4", "fd:"], timeout, output=stream)


def _video(raw, mime):
    ffmpeg, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not probe:
        return None
    demuxer = "mov" if mime == "video/mp4" else "matroska"
    with tempfile.TemporaryDirectory(prefix="atlas-media-") as folder:
        source, target = Path(folder) / "input", Path(folder) / "output.mp4"
        source.write_bytes(raw)
        duration, audio = _probe(probe, source, demuxer)
        if not 0 < duration <= 240 or len(raw) * 8 / duration < 1_500_000:
            return None
        # Preserve timestamps for Mod markers. Never publish an output cut short by -fs.
        _encode(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-threads",
                "2",
                "-f",
                demuxer,
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-filter_threads",
                "2",
                "-vf",
                "scale=w='min(1920,iw)':h='min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                "-fps_mode",
                "vfr",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-moov_size",
                str(32768 + int(duration * 4096)),
                "-fs",
                str(len(raw)),
            ],
            target,
            35,
        )
        if target.stat().st_size >= len(raw) * 0.95:
            return None
        encoded_duration, encoded_audio = _probe(probe, target, "mov")
        if encoded_audio != audio or not abs(duration - encoded_duration) <= 0.15:
            return None
        return target.read_bytes()


def compress(raw: bytes, mime: str) -> bytes:
    """Keep originals for small uploads, busy workers, failures and negligible gains."""
    if mime in ("image/jpeg", "image/png", "image/webp") and len(raw) >= _IMAGE_THRESHOLD:
        slots = _IMAGES
    elif mime in ("video/mp4", "video/webm") and len(raw) >= _VIDEO_THRESHOLD:
        slots = _VIDEOS
    else:
        return raw
    if not slots.acquire(blocking=False):
        return raw
    try:
        result = _image(raw) if slots is _IMAGES else _video(raw, mime)
        return result if result and len(result) < len(raw) * 0.95 else raw
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, RuntimeError, SyntaxError):
        return raw
    finally:
        slots.release()
