"""Handle revisions of a numbered Mojang asset index after all objects are ready."""

import hashlib
import re

from .files import commit_file, destination, temporary


def _read_index(target):
    if target.resolve() != target or target.is_symlink():
        raise ValueError("资源索引不能使用目录链接或文件链接")
    if not target.exists():
        return None
    if not target.is_file() or target.stat().st_size > 64 * 1024 * 1024:
        raise ValueError(f"已有文件 {target.name} 不是常规资源索引，请先备份移走")
    return target.read_bytes()


def _publish_index(target, previous, content):
    """The same numeric asset index can be revised after a game release."""
    current = _read_index(target)
    if current == content:
        return
    if current != previous:
        raise ValueError("安装期间资源索引已变化，请重新安装")
    with temporary(target) as part:
        part.write_bytes(content)
        if previous is None:
            commit_file(part, target)
            return
        backup = target.with_name(f"{target.name}.{hashlib.sha1(previous).hexdigest()}.bak")
        if not backup.exists():
            with temporary(backup) as copy:
                copy.write_bytes(previous)
                commit_file(copy, backup)
        if _read_index(backup) != previous:
            raise ValueError("无法核对资源索引备份，已保留原索引")
        if _read_index(target) != previous:
            raise ValueError("安装期间资源索引已变化，请重新安装")
        part.replace(target)


def prepare_asset_index(root, game, content):
    # Only the verified Mojang index is mutable. Never relax fetch() for jars,
    # libraries, Java or other existing files in a shared installation.
    name = game["assets"]
    if not re.fullmatch(r"[0-9]+", name) or hashlib.sha1(content).hexdigest() != game["assetIndex"]["sha1"]:
        raise ValueError("资源索引清单校验失败")
    target = destination(root, f"assets/indexes/{name}.json")
    previous = _read_index(target)
    return lambda: _publish_index(target, previous, content)
