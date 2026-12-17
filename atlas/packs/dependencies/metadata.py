"""Read only ZIP directory, file headers and Fabric manifests. Never extract or execute JARs."""

import hashlib
import io
import json
import os
import re
import struct
import urllib.request
import zipfile
import zlib
from http.client import HTTPException as TransportError
from pathlib import Path
from time import monotonic

MB = 1024 * 1024
MAX_META = 256 * 1024
INVALID = (
    OSError,
    TransportError,
    TypeError,
    ValueError,
    KeyError,
    RuntimeError,
    zipfile.BadZipFile,
    EOFError,
    struct.error,
    zlib.error,
    OverflowError,
    NotImplementedError,
)
FIELDS = ("depends", "breaks", "recommends", "conflicts", "suggests")


class _Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, start, stop, size):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "BlockAtlas/1.0",
            "Accept-Encoding": "identity",
            "Range": f"bytes={start}-{stop - 1}",
        },
    )
    with urllib.request.build_opener(_Direct).open(req, timeout=4) as res:
        if res.status != 206 or res.headers.get("Content-Range") != f"bytes {start}-{stop - 1}/{size}":
            raise ValueError("CDN 未提供所请求的文件范围")
        return res.read(stop - start + 1)


class Ranges(io.RawIOBase):
    """Read-through seekable stream with strict per-file network budgets."""

    def __init__(self, url, size):
        self.url, self.size, self.pos = url, size, 0
        self.blocks = []
        self.deadline = monotonic() + 10
        self.remaining = 2 * MB

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        pos = (0, self.pos, self.size)[whence] + offset
        if pos < 0:
            raise OSError("invalid ZIP offset")
        self.pos = pos
        return pos

    def read(self, size=-1):
        start = self.pos
        stop = min(self.size, start + size) if size >= 0 else self.size
        if stop <= start:
            return b""
        for base, data in self.blocks:
            if base <= start and base + len(data) >= stop:
                self.pos = stop
                return data[start - base : stop - base]
        base = max(0, start - 65536) if stop == self.size else start
        end = min(self.size, max(stop, start + 8192))
        if end - base > self.remaining or len(self.blocks) >= 8 or monotonic() > self.deadline:
            raise ValueError("远程元数据读取超出预算")
        data = fetch(self.url, base, end, self.size)
        if len(data) != end - base:
            raise ValueError("ZIP 分段不完整")
        self.remaining -= len(data)
        self.blocks.append((base, data))
        self.pos = stop
        return data[start - base : stop - base]


def _read(jar, name, limit):
    info = jar.getinfo(name)
    if info.file_size > limit or info.compress_size > limit + 1024 or info.flag_bits & 1:
        raise ValueError("JAR 元数据异常")
    return jar.read(info)


def read_manifest(source, *, remote=False, depth=0, budget=None):
    if budget is None:
        budget = [128, 64 * MB]
    if depth > 5 or budget[0] <= 0:
        raise ValueError("嵌套 JAR 超出限制")
    budget[0] -= 1
    with zipfile.ZipFile(source) as jar:
        if depth and "fabric.mod.json" not in jar.NameToInfo:
            return None
        data = json.loads(_read(jar, "fabric.mod.json", MAX_META).decode("utf-8-sig"))
        if not isinstance(data, dict) or not all(
            isinstance(data.get(k), str) and 0 < len(data[k]) <= 256 for k in ("id", "version")
        ):
            raise ValueError("缺少 Fabric 标识或版本")
        result = {"id": data["id"], "version": data["version"], "environment": data.get("environment", "*")}
        for key in FIELDS:
            values = data.get(key, {})
            if not isinstance(values, dict) or len(values) > 1024:
                raise ValueError("依赖声明格式错误")
            for value in values.values():
                if not isinstance(value, str) and not (
                    isinstance(value, list) and all(isinstance(v, str) for v in value)
                ):
                    raise ValueError("依赖版本格式错误")
            if values:
                result[key] = values
        aliases = data.get("provides", [])
        if not isinstance(aliases, list) or not all(isinstance(s, str) for s in aliases):
            raise ValueError("别名格式错误")
        if aliases:
            result["provides"] = aliases
        for item in data.get("jars") or []:
            if remote:
                result["partial"] = True
                break
            if not isinstance(item, dict) or not isinstance(item.get("file"), str):
                raise ValueError("嵌套 JAR 格式错误")
            raw = _read(jar, item["file"], min(budget[1], 32 * MB))
            budget[1] -= len(raw)
            nested = read_manifest(io.BytesIO(raw), depth=depth + 1, budget=budget)
            if nested:
                result.setdefault("nested", []).append(nested)
    return result


def _installed(file, sha, cache):
    if os.environ.get("ATLAS_MODE", "standalone") not in ("standalone", "local"):
        return None
    from atlas.launch import spec

    name = Path(file.get("path") or "").name
    if not name.endswith(".jar") or ":" in name:
        return None
    path = spec.minecraft_dir() / "mods" / name
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != file.get("fileSize"):
            return None
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha512").hexdigest() != sha:
                return None
            stream.seek(0)
            return cache.json("manifest", "verified-v1:" + sha, lambda: read_manifest(stream))
    except INVALID:
        return None


def probe(entry, cache):
    file = entry.get("file") or {}
    sha = str((file.get("hashes") or {}).get("sha512", "")).lower()
    url = next(iter(file.get("downloads") or []), "")
    size = file.get("fileSize")
    if not re.fullmatch(r"[a-f0-9]{128}", sha) or not isinstance(size, int) or not 22 <= size <= 128 * MB:
        return None
    local = _installed(file, sha, cache)
    if local:
        return local
    if not re.fullmatch(r"https://cdn\.modrinth\.com/data/[\w-]+/versions/[\w-]+/[^/?#\\\s]+", url):
        return None
    try:
        return cache.json(
            "manifest", "fabric-v1:" + sha, lambda: read_manifest(Ranges(url, size), remote=True)
        )
    except INVALID:
        return None


def modrinth_edges(release, slug_for):
    """Translate release references once, both for browsing and download verification."""
    required, conflicts = [], []
    pins, excludes = {}, {}
    for dep in release.get("dependencies", []):
        kind = dep.get("dependency_type")
        if kind not in ("required", "incompatible"):
            continue
        ref = dep.get("project_id")
        if not ref:
            raise ValueError("此项目含未解析的依赖，请先人工核对")
        slug = slug_for(ref)
        names, versions = (required, pins) if kind == "required" else (conflicts, excludes)
        if slug not in names:
            names.append(slug)
        if dep.get("version_id"):
            versions[slug] = dep["version_id"]
    return dict(
        required=required, conflicts=conflicts, required_versions=pins, incompatible_versions=excludes
    )
