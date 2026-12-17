"""Authenticated access to public resource images and local cache management."""
from io import BytesIO
from typing import Literal
from urllib.parse import urlsplit

import requests
from fastapi import Depends, HTTPException, Query, Request, Response
from PIL import Image
from pydantic import BaseModel, Field

from .cache import MB, Content

MAX_IMAGE = 16 * MB


class CacheLimit(BaseModel):
    limit_mb: int = Field(strict=True, ge=1, le=4096)


def _image_url(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.netloc == "cdn.modrinth.com"
                and not parsed.fragment and "\\" not in url
                and not any(ord(ch) < 32 for ch in url)):
            return url
    except ValueError:
        pass
    raise HTTPException(422, "只允许 Modrinth 图库地址")


def download_image(url):
    try:
        with requests.get(url, stream=True, timeout=(4, 12), allow_redirects=False,
                          headers={"User-Agent": "BlockAtlas-ResourceLibrary/1.0"}) as response:
            if response.status_code != 200:
                raise HTTPException(502, "无法获取图片")
            data = bytearray()
            for block in response.iter_content(65536):
                data.extend(block)
                if len(data) > MAX_IMAGE:
                    raise HTTPException(413, "图片超过 16 MB")
        with Image.open(BytesIO(data), formats=("JPEG", "WEBP", "PNG", "GIF", "AVIF")) as image:
            if image.width * image.height > 32_000_000:
                raise HTTPException(413, "图片分辨率过高")
            mime = Image.MIME[image.format]
            image.verify()
        return Content(bytes(data), mime)
    except (requests.RequestException, OSError, ValueError, KeyError, SyntaxError,
            Image.DecompressionBombError) as exc:
        raise HTTPException(502, "图片暂时不可用") from exc


def _can_manage(request, user):
    return user["role"] == "admin" or (request.app.state.mode != "cloud" and bool(
        request.client and request.client.host in ("127.0.0.1", "::1")))


def register_cache_routes(app, current):
    cache = app.state.resource_cache
    auth = Depends(current)

    @app.get("/api/resource-cache/image")
    def image(url: str = Query(max_length=2048), kind: Literal["icon", "preview"] = "preview", user=auth):
        source = _image_url(url)
        item = cache.get(kind, source, lambda: download_image(source))
        return Response(item.data, media_type=item.mime)

    @app.get("/api/resource-cache")
    def stats(request: Request, user=auth):
        return {**cache.stats(), "can_manage": _can_manage(request, user)}

    @app.put("/api/resource-cache")
    def resize(request: Request, body: CacheLimit, user=auth):
        if not _can_manage(request, user):
            raise HTTPException(403, "请在运行工坊的电脑上修改缓存设置")
        cache.resize(body.limit_mb)
        return {**cache.stats(), "can_manage": True}

    @app.delete("/api/resource-cache")
    def clear(request: Request, user=auth):
        if not _can_manage(request, user):
            raise HTTPException(403, "请在运行工坊的电脑上清理缓存")
        cache.clear()
        return {**cache.stats(), "can_manage": True}
