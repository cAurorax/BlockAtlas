"""Local world paths, session locks and staged ZIP operations."""

import hashlib
import os
import shutil
import stat
import zipfile
import zlib
from pathlib import PureWindowsPath

from fastapi import HTTPException

from .nbt import NBT_LIMIT, NbtReader

IMPORT_LIMIT = 200 << 20


def valid_name(name):
    return (
        bool(name)
        and name not in (".", "..")
        and not name.endswith((".", " "))
        and not any(c in '/\\:<>"|?*' or ord(c) < 32 for c in name)
        and len(name.encode()) <= 255
        and not PureWindowsPath(name).is_reserved()
    )


def is_link(path):
    # On Windows a directory junction can leave the game folder just like a symlink.
    if os.name == "nt" and os.path.lexists(path):
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return path.is_symlink()


def child_path(folder, name):
    if not valid_name(name):
        raise HTTPException(422, "文件名无效")
    path = folder / name
    if is_link(path):
        raise HTTPException(422, "不能操作符号链接")
    return path


def directory(path):
    if is_link(path):
        raise HTTPException(422, "目录不能是符号链接")
    path.mkdir(exist_ok=True, parents=True)
    return path


def metadata(folder):
    level = child_path(folder, "level.dat")
    try:
        if not level.is_file() or level.stat().st_size > NBT_LIMIT:
            raise ValueError()
        data = NbtReader(level.read_bytes()).read()["Data"]
        gen = data.get("WorldGenSettings", {})
        version = data.get("Version", {})
        seed = gen.get("seed", data.get("RandomSeed"))
        return dict(
            name=str(data.get("LevelName") or folder.name),
            mode=int(data.get("GameType", -1)),
            difficulty=int(data.get("Difficulty", -1)),
            hardcore=bool(data.get("hardcore")),
            cheats=bool(data.get("allowCommands")),
            seed=str(seed) if isinstance(seed, int) else "",
            version=str(version.get("Name", "")),
            last_played=int(data.get("LastPlayed", 0)),
            time=int(data.get("Time", 0)),
        )
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        EOFError,
        zlib.error,
        OverflowError,
    ) as exc:
        raise HTTPException(422, "无法解析 level.dat") from exc


def tree(folder):
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            if is_link(path) or not (path.is_dir() or path.is_file()):
                raise HTTPException(422, "存档包含链接或特殊文件")
            yield path
            if path.is_dir():
                pending.append(path)


def check_idle(folder):
    """Probe Java Edition's session lock without modifying or creating it."""
    lock = child_path(folder, "session.lock")
    if not lock.exists():
        return
    if not lock.is_file():
        raise HTTPException(422, "无效的世界会话锁")
    try:
        with lock.open("rb") as handle:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBRLCK, 1)
            else:
                import fcntl

                fcntl.lockf(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError as exc:
        raise HTTPException(409, "世界正在使用或无法获取会话锁，请退出该世界后重试") from exc


def archive(folder, target):
    check_idle(folder)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as out:
        for path in tree(folder):
            out.write(path, path.relative_to(folder))


def extract(source, stage, importing, limit=IMPORT_LIMIT):
    """Build the replacement privately. Publish only after all members validate."""
    try:
        with zipfile.ZipFile(source) as z:
            members = z.infolist()
            if importing and (len(members) > 5000 or sum(m.file_size for m in members) > limit):
                raise HTTPException(422, "存档超过 5000 项或解压后超过 200 MB")
            for m in members:
                parts = m.orig_filename.removesuffix("/").split("/")
                if (
                    not all(valid_name(p) for p in parts)
                    or len(parts) > 128
                    or stat.S_IFMT(m.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
                ):
                    raise HTTPException(422, "压缩包内含无效路径或链接")
                dest = stage.joinpath(*parts)
                if m.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as inp, dest.open("xb") as out:
                    shutil.copyfileobj(inp, out, 1 << 20)
        root = stage
        if importing and not (stage / "level.dat").is_file():
            entries = list(stage.iterdir())
            if len(entries) == 1 and entries[0].is_dir():
                root = entries[0]
        metadata(root)
        return root
    except (
        zipfile.BadZipFile,
        RuntimeError,
        ValueError,
        EOFError,
        zlib.error,
        FileExistsError,
        IsADirectoryError,
        NotADirectoryError,
    ) as exc:
        raise HTTPException(422, "无效的世界压缩包") from exc


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            checksum.update(chunk)
    return checksum.hexdigest()


def replace_world(path, stage, previous):
    """Keep the previous world outside temporary cleanup until publication succeeds."""
    try:
        path.rename(previous)
        try:
            stage.rename(path)
        except BaseException:
            previous.rename(path)
            raise
    except PermissionError as exc:
        if previous.exists():
            raise HTTPException(409, f"存档回滚受阻，原存档保留在 {previous.name}，请解除占用后检查") from exc
        raise HTTPException(409, "存档被占用或没有写入权限，请退出世界、关闭占用程序并检查权限后重试") from exc
    try:
        shutil.rmtree(previous)
    except PermissionError as exc:
        raise HTTPException(409, f"世界已恢复，旧目录 {previous.name} 被占用，暂时无法清理，无需重复恢复") from exc
