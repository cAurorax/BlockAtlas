"""Per-worker HTTP sessions with mirror fallback and mandatory file digests."""

import hashlib
import json
import os
import re
import threading
from time import monotonic
from urllib.parse import urlsplit

import requests

from .files import commit_file, destination, temporary

# Source mapping: https://bmclapidoc.bangbang93.com/
MIRROR = "https://bmclapi2.bangbang93.com"
PREFIX = {
    "piston-data.mojang.com": "",
    "piston-meta.mojang.com": "",
    "launcher.mojang.com": "",
    "launchermeta.mojang.com": "",
    "libraries.minecraft.net": "/maven",
    "maven.fabricmc.net": "/maven",
    "resources.download.minecraft.net": "/assets",
}


def mirror_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in PREFIX:
        raise ValueError("清单中的下载地址不受支持")
    return MIRROR + PREFIX[parts.netloc] + parts.path


class Sources:
    def __init__(self, task, stack):
        self.task = task
        self.stack = stack
        self.local = threading.local()
        self.lock = threading.Lock()
        self.errors = 0
        self.retry_at = 0

    def session(self):
        if not hasattr(self.local, "session"):
            with self.lock:
                session = self.stack.enter_context(requests.Session())
            session.headers["User-Agent"] = "BlockAtlas/1.0"
            self.local.session = session
        return self.local.session

    def official(self, url):
        """Unsigned root manifests and checksums always come from their owner."""
        self.task.checkpoint()
        with self.session().get(url, timeout=(5, 15)) as res:
            res.raise_for_status()
            self.task.checkpoint()
            return res.content

    def get(self, url, sha1, output, size=0):
        """Try BMCLAPI first, then the canonical URL on error or hash mismatch."""
        if not re.fullmatch("[0-9a-f]{40}", sha1):
            raise ValueError("下载清单缺少有效的 SHA-1 校验值")
        mirror = mirror_url(url)
        with self.lock:
            urls = [mirror, url] if self.retry_at <= monotonic() else [url]
        for source in urls:
            self.task.checkpoint()
            digest = hashlib.sha1()
            output.seek(0)
            output.truncate()
            try:
                with self.session().get(source, stream=True, timeout=(4, 12)) as res:
                    res.raise_for_status()
                    for chunk in res.iter_content(64 * 1024):
                        self.task.checkpoint()
                        if output.tell() + len(chunk) > (size or 64 * 1024 * 1024):
                            raise ValueError("文件过大")
                        output.write(chunk)
                        digest.update(chunk)
                if digest.hexdigest() != sha1 or (size and size != output.tell()):
                    raise ValueError("文件校验失败")
            except (requests.RequestException, ValueError) as exc:
                if source == url:
                    raise RuntimeError(
                        f"{urlsplit(url).path.split('/')[-1]} 下载或校验失败，请检查网络后重试"
                    ) from exc
                with self.lock:
                    self.errors += 1
                    if self.errors >= 4:
                        # Avoid thousands of timeouts if the mirror is offline.
                        self.retry_at = monotonic() + 60
                continue
            if source == mirror:
                with self.lock:
                    self.errors = 0
            return

    def verified_bytes(self, desc):
        from io import BytesIO

        output = BytesIO()
        self.get(desc["url"], desc["sha1"], output, desc.get("size"))
        return output.getvalue()

    def document(self, desc):
        return json.loads(self.verified_bytes(desc))

    def fetch(self, root, file):
        self.task.checkpoint()
        path = destination(root, file.path)
        if path.exists():
            with path.open("rb") as f:
                digest = hashlib.file_digest(f, "sha1").hexdigest()
            if digest == file.sha1:
                return path.stat().st_size
            raise ValueError(f"已有文件 {path.name} 校验不符，请先备份移走或选择空目录")
        with temporary(path) as part:
            with part.open("wb") as out:
                self.get(file.url, file.sha1, out, file.size)
            self.task.checkpoint()
            if file.executable and os.name != "nt":
                part.chmod(0o755)
            size = part.stat().st_size
            commit_file(part, path)
            return size
