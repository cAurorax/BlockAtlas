"""Shared filesystem primitives. Ordinary downloads never replace an existing file."""

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def temporary(target):
    """Only completed files become visible, even on cancellation or retry."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as f:
        part = Path(f.name)
    try:
        yield part
    finally:
        part.unlink(missing_ok=True)


def destination(root, relative):
    candidate = root / relative
    if not candidate.resolve().is_relative_to(root):
        raise ValueError("文件位置超出游戏目录")
    return candidate


def commit_file(part, target):
    """Publish atomically without replacing another launcher's existing file."""
    if os.name == "nt":
        part.rename(target)  # Windows rename refuses an existing destination.
    else:
        os.link(part, target)


def publish_metadata(target, data):
    if target.exists():
        # Keep the player's existing profile, including launcher customizations.
        if json.loads(target.read_bytes()).get("id") != data["id"]:
            raise ValueError(f"{target.name} 版本冲突，请选择其他安装目录")
        return
    with temporary(target) as part:
        part.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        commit_file(part, target)
