"""Install a verified draft snapshot into a profile's own game directory."""

import hashlib
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException

from . import spec


class DirectDownload(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(url, destination, size):
    request = Request(url, headers={"User-Agent": "BlockAtlas-CourseDemo/2.0"})
    with build_opener(DirectDownload).open(request, timeout=15) as reply, destination.open("wb") as output:
        for chunk in iter(lambda: reply.read(128 * 1024), b""):
            size -= len(chunk)
            if size < 0:
                raise OSError("下载内容超过清单中的大小")
            output.write(chunk)


def manifest(state, catalog):
    slugs = set(state["mods"])
    known = {**catalog, **state.get("pins", {})}
    files = {}
    names = set()
    for slug in state["mods"]:
        item = known.get(slug)
        if not item:
            raise HTTPException(422, f"草稿中的 {slug} 缺少版本资料")
        missing = set(item.get("required", ())) - slugs
        if missing:
            raise HTTPException(422, f"{item['title']} 缺少必需前置：{', '.join(sorted(missing))}")
        conflicts = slugs.intersection(item.get("conflicts", ()))
        if conflicts:
            raise HTTPException(422, f"{item['title']} 与 {', '.join(sorted(conflicts))} 冲突")
        file = item.get("file", {})
        name = file.get("path", "").removeprefix("mods/")
        sha = file.get("hashes", {}).get("sha512", "")
        size = file.get("fileSize", 0)
        urls = file.get("downloads", [])
        url = urls[0] if urls else ""
        parsed = urlsplit(url)
        invalid_name = (
            not name.lower().endswith(".jar") or len(name) > 255
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", name.split(".")[0].rstrip(), re.I)
        )
        if (invalid_name or file.get("path") != "mods/" + name or name.casefold() in names
                or not re.fullmatch(r"[a-fA-F0-9]{128}", sha) or not isinstance(size, int) or size <= 0
                or parsed.scheme != "https" or parsed.netloc != "cdn.modrinth.com"
                or not parsed.path.startswith("/data/")):
            raise HTTPException(422, f"{item['title']} 缺少可校验的试玩下载资料或文件名重复")
        names.add(name.casefold())
        files[name] = (url, size, sha.lower())
    return files


def verified(file, size, digest):
    if not file.is_file() or file.stat().st_size != size:
        return False
    calculated = hashlib.sha512()
    with file.open("rb") as handle:
        for chunk in iter(lambda: handle.read(128 * 1024), b""):
            calculated.update(chunk)
    return calculated.hexdigest() == digest


def prepare(uid, profile_id, files):
    directory = spec.root_dir() / "trial-instances" / str(uid) / str(profile_id)
    mods = directory / "mods"
    backup = directory / ".previous-mods"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if backup.exists() and not mods.exists():
            backup.rename(mods)
        if mods.is_dir() and {item.name for item in mods.iterdir()} == files.keys() and all(
            verified(mods / name, size, digest) for name, (_, size, digest) in files.items()
        ):
            return directory
        with tempfile.TemporaryDirectory(prefix=".trial-", dir=directory) as temp:
            staged = Path(temp) / "mods"
            staged.mkdir()
            for name, (url, size, digest) in files.items():
                cached = mods / name
                if verified(cached, size, digest):
                    shutil.copyfile(cached, staged / name)
                else:
                    try:
                        download(url, staged / name, size)
                    except OSError as exc:
                        raise HTTPException(502, f"试玩文件下载失败：{name}") from exc
                if not verified(staged / name, size, digest):
                    raise HTTPException(502, f"试玩文件校验失败：{name}")
            if backup.exists():
                shutil.rmtree(backup)
            if mods.exists():
                mods.rename(backup)
            try:
                # Place a complete directory at once, after every file has passed verification.
                staged.rename(mods)
            except OSError:
                if backup.exists():
                    backup.rename(mods)
                raise
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
    except OSError as exc:
        raise HTTPException(409, "无法更新独立试玩目录，请关闭占用文件的程序后重试") from exc
    return directory
