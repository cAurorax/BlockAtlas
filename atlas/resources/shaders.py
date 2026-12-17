"""Modrinth shader discovery and per-user local shader library."""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.database.connection import literal_pattern

API_BASE = "https://api.modrinth.com/v2/"
CDN_HOST = "cdn.modrinth.com"
MAX_DOWNLOAD = 256 * 1024 * 1024
PROJECT_ID_RE = re.compile(r"[A-Za-z0-9]{3,64}\Z")
VERSION_ID_RE = re.compile(r"[A-Za-z0-9]{3,64}\Z")
GAME_VERSION_RE = re.compile(r"\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\Z")
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_host: str):
        super().__init__()
        self.allowed_host = allowed_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        if old.scheme != "https" or new.scheme != "https" or new.hostname != self.allowed_host or new.username or new.password:
            raise HTTPException(422, "下载地址跳转到未获准的主机")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _valid_filename(filename: str) -> bool:
    if not filename or len(filename) > 200 or filename in {".", ".."}:
        return False
    if any(ord(ch) < 32 or ch in '<>:"/\\|?*' for ch in filename):
        return False
    if filename.endswith((".", " ")) or Path(filename).stem.upper() in WINDOWS_RESERVED:
        return False
    return filename.lower().endswith((".zip", ".shaderpack"))


class DownloadInput(BaseModel):
    version_id: str | None = Field(default=None, min_length=3, max_length=64)


def _api(path: str):
    request = urllib.request.Request(
        API_BASE + path, headers={"User-Agent": "BlockAtlas/1.0 (shader library)"}
    )
    try:
        opener = urllib.request.build_opener(_SameHostRedirect("api.modrinth.com"))
        with opener.open(request, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(404, "Modrinth 光影项目或版本不存在") from exc
        raise HTTPException(502, "Modrinth 服务暂不可用") from exc
    except Exception as exc:
        raise HTTPException(502, "Modrinth 服务暂不可用") from exc


def _versions(project_id: str, game_version: str):
    params = urllib.parse.urlencode({"game_versions": json.dumps([game_version])})
    result = _api(f"project/{urllib.parse.quote(project_id, safe='')}/version?{params}")
    return [v for v in result if isinstance(v, dict)]


def _version_files(version: dict) -> list[dict]:
    """Drop malformed records before display or primary file selection."""
    files = version.get("files")
    return [f for f in files if isinstance(f, dict)] if isinstance(files, list) else []


def _safe_file(version: dict):
    files = _version_files(version)
    # Validate the advertised primary. A bad primary must not silently switch
    # a pinned release to some other asset.
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not isinstance(primary, dict):
        raise HTTPException(422, "该光影版本没有可下载文件")
    filename = str(primary.get("filename") or "")
    url = str(primary.get("url") or "")
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError as exc:
        raise HTTPException(422, "该光影文件不符合安全下载要求") from exc
    if not _valid_filename(filename) or parsed.scheme != "https" or parsed.hostname != CDN_HOST or parsed.username or parsed.password:
        raise HTTPException(422, "该光影文件不符合安全下载要求")
    hashes = primary.get("hashes")
    if not isinstance(hashes, dict):
        raise HTTPException(422, "Modrinth 未提供有效的文件校验值")
    sha1, sha512 = hashes.get("sha1"), hashes.get("sha512")
    if not (
        isinstance(sha1, str) and re.fullmatch(r"[a-fA-F0-9]{40}", sha1)
        and isinstance(sha512, str) and re.fullmatch(r"[a-fA-F0-9]{128}", sha512)
    ):
        raise HTTPException(422, "Modrinth 未提供有效的文件校验值")
    try:
        size = int(primary.get("size") or 0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(422, "Modrinth 未提供有效的文件大小") from exc
    if size <= 0 or size > MAX_DOWNLOAD:
        raise HTTPException(413, "光影文件大小超出本地库限制")
    return primary, filename, url, size, sha1.lower(), sha512.lower()


def resolve_shader(project_id: str, version_id: str | None = None) -> tuple[str, dict]:
    if not PROJECT_ID_RE.fullmatch(project_id) or (version_id and not VERSION_ID_RE.fullmatch(version_id)):
        raise HTTPException(422, "光影项目或版本标识无效")
    project = _api("project/" + project_id)
    if project.get("project_type") != "shader":
        raise HTTPException(422, "该项目不是光影包")
    versions = _versions(project_id, "1.20.1")
    release = next((v for v in versions if (not version_id or v.get("id") == version_id) and v.get("version_type") == "release" and "iris" in v.get("loaders", [])), None)
    if not release:
        raise HTTPException(422, "没有找到适配 Minecraft 1.20.1 和 Iris 的正式版光影")
    _, filename, url, size, sha1, sha512 = _safe_file(release)
    key = f"{project['id']}-{release['id']}"
    entry = {**_public_project(project, versions, "1.20.1"), "project_id": project['id'], "project_slug": project['slug'],
             "id": release['id'], "slug": key, "title": project.get('title') or project_id,
             "version": release.get('version_number', ''), "loaders": release.get('loaders', []),
             "game_versions": release.get('game_versions', []),
             "file": {"path": "shaderpacks/" + filename, "hashes": {"sha1": sha1, "sha512": sha512},
                      "downloads": [url], "fileSize": size, "env": {"client": "required", "server": "unsupported"}}}
    return key, entry


def _search_projects(search, version, category="", sort="relevance", page=1, page_size=20, *, iris=False, offset=None):
    facets = [["project_type:shader"], [f"versions:{version}"]]
    if iris:
        facets.append(["categories:iris"])
    if category:
        facets.append([f"categories:{category}"])
    params = urllib.parse.urlencode({
        "query": search.strip(), "limit": page_size, "offset": (page - 1) * page_size if offset is None else offset,
        "index": sort, "facets": json.dumps(facets),
    })
    return _api("search?" + params)


def search_candidates(term, *, limit=12, offset=0):
    """Use typed facets for tags, full-text search for names and other keywords."""
    tags = {"low", "potato", "medium", "high", "vanilla-like", "realistic", "semi-realistic",
            "fantasy", "cartoon", "reflections", "shadows", "pbr", "bloom", "colored-lighting"}
    category = term if term in tags else ""
    query = "" if category or term == "iris" else term
    hits = _search_projects(query, "1.20.1", category, page_size=limit, iris=True, offset=offset)["hits"]
    return [hit for hit in hits if hit.get("project_type") == "shader" and hit.get("title")
            and PROJECT_ID_RE.fullmatch(hit.get("project_id") or "")
            and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", hit.get("slug") or "")]


def match_shader(term, entries):
    """Match a single version or project, never the first substring search hit."""
    def normalized(value):
        return " ".join((value or "").casefold().split())

    needle = normalized(term)
    if not needle:
        raise HTTPException(422, "请指定光影包名称，例如「加入光影 BSL Shaders」")
    if term in entries:
        return term
    matches = []
    for key, item in entries.items():
        title = normalized(item.get("title") or item.get("name"))
        aliases = {title, re.sub(r"\s+shaders?$", "", title), normalized(item.get("project_slug"))}
        if term == item.get("project_id") or needle in aliases:
            matches.append(key)
    if len(matches) > 1:
        raise HTTPException(422, "匹配到多个光影包或版本，请指定完整项目标识或版本键")
    return matches[0] if matches else None


def resolve_shader_name(term):
    """Resolve an explicit name, project slug or ID using the normal Iris release checks."""
    if re.fullmatch(r"[A-Za-z0-9_-]{3,64}", term):
        try:
            project = _api("project/" + term)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
        else:
            if project.get("project_type") == "shader":
                return resolve_shader(project["id"])
    hits = _search_projects(term, "1.20.1").get("hits", [])
    entries = {hit["project_id"]: {**hit, "project_slug": hit.get("slug")}
               for hit in hits if hit.get("project_id")}
    project_id = match_shader(term, entries)
    if not project_id:
        raise HTTPException(422, "没有精确匹配的光影包，请提供资源库中的完整名称或项目 ID")
    return resolve_shader(project_id)


def _download(url: str, expected_size: int, expected_sha1: str, expected_sha512: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "BlockAtlas/1.0 (shader library)"})
    try:
        opener = urllib.request.build_opener(_SameHostRedirect(CDN_HOST))
        with opener.open(request, timeout=45) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https" or final.hostname != CDN_HOST:
                raise HTTPException(422, "下载地址跳转到未获准的主机")
            content_length = response.headers.get("Content-Length")
            if content_length and (not content_length.isdigit() or int(content_length) != expected_size):
                raise HTTPException(502, "下载文件大小与 Modrinth 元数据不一致")
            chunks, total = [], 0
            while True:
                chunk = response.read(min(1024 * 1024, MAX_DOWNLOAD + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_DOWNLOAD:
                    raise HTTPException(413, "光影文件超过本地库大小限制")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, "光影文件下载失败") from exc
    data = b"".join(chunks)
    if total != expected_size:
        raise HTTPException(502, "下载文件大小校验失败")
    if hashlib.sha1(data).hexdigest() != expected_sha1 or hashlib.sha512(data).hexdigest() != expected_sha512:
        raise HTTPException(502, "下载文件哈希校验失败")
    return data


def _public_project(project: dict, versions: list[dict], game_version: str):
    latest = next((v for v in versions if v.get("version_type") == "release"), versions[0] if versions else {})
    return {
        "id": project.get("id", ""),
        "slug": project.get("slug", ""),
        "name": project.get("title") or project.get("slug", ""),
        "author": project.get("team", ""),
        "description": project.get("description", ""),
        "version": latest.get("version_number", ""),
        "thumbnail_url": project.get("icon_url") or "",
        "downloads": int(project.get("downloads") or 0),
        "updated_at": project.get("updated", ""),
        "source_url": f"https://modrinth.com/shader/{project.get('slug', '')}",
        "game_versions": [game_version],
    }


def _library_item(row):
    item = json.loads(row["metadata_json"])
    item.update(
        id=row["project_id"], project_id=row["project_id"], version_id=row["version_id"],
        slug=row["slug"], filename=row["filename"], size=row["size"], sha1=row["sha1"],
        sha512=row["sha512"], downloaded_at=row["downloaded_at"],
    )
    return item


def install(app, db, current_user):
    shader_root = Path(app.state.db.path).parent / "shaders"
    shader_root.mkdir(parents=True, exist_ok=True)
    app.state.shader_root = shader_root
    with db.connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS shader_library(
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL, version_id TEXT NOT NULL, slug TEXT NOT NULL,
            metadata_json TEXT NOT NULL, file_path TEXT NOT NULL, filename TEXT NOT NULL,
            size INTEGER NOT NULL, sha1 TEXT NOT NULL, sha512 TEXT NOT NULL,
            downloaded_at TEXT NOT NULL, PRIMARY KEY(uid,project_id,version_id))""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_shader_library_user ON shader_library(uid, downloaded_at DESC)")
        con.execute("CREATE TABLE IF NOT EXISTS shader_bookmarks(uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, project_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(uid, project_id))")

    @app.get("/api/shaders/bookmarks")
    def shader_bookmarks(user=Depends(current_user)):
        with db.connect() as con:
            return [json.loads(row[0]) for row in con.execute("SELECT data FROM shader_bookmarks WHERE uid=? ORDER BY rowid DESC", (user["id"],))]

    @app.put("/api/shaders/bookmarks/{project_id}")
    def toggle_shader_bookmark(project_id: str, user=Depends(current_user)):
        if not PROJECT_ID_RE.fullmatch(project_id):
            raise HTTPException(422, "项目标识无效")
        with db.connect() as con:
            found = con.execute("SELECT 1 FROM shader_bookmarks WHERE uid=? AND project_id=?", (user["id"], project_id)).fetchone()
            if found:
                con.execute("DELETE FROM shader_bookmarks WHERE uid=? AND project_id=?", (user["id"], project_id))
                return {"saved": False}
        project = _api("project/" + urllib.parse.quote(project_id, safe=""))
        if project.get("project_type") != "shader":
            raise HTTPException(422, "该项目不是光影包")
        item = _public_project(project, [], "1.20.1")
        item["categories"] = (project.get("categories") or []) + (project.get("additional_categories") or [])
        with db.connect() as con:
            con.execute("INSERT OR IGNORE INTO shader_bookmarks VALUES(?,?,?)", (user["id"], project["id"], json.dumps(item, ensure_ascii=False)))
        return {"saved": True, "item": item}

    @app.get("/api/shaders")
    def discover_shaders(
        search: str = Query(default="", max_length=100),
        version: str = Query(default="1.20.1", max_length=16),
        sort: str = Query(default="relevance", pattern="^(relevance|downloads|updated)$"),
        category: str = Query(default="", pattern="^(|iris|optifine|low|high|shadows|reflections)$"),
        page: int = Query(default=1, ge=1, le=10000),
        page_size: int = Query(default=20, ge=1, le=50),
        _user= Depends(current_user),
    ):
        if not GAME_VERSION_RE.fullmatch(version):
            raise HTTPException(422, "游戏版本格式无效")
        params = (search, version, category, sort, page, page_size)
        result = app.state.resource_cache.json(
            "search", "shader/" + repr(params), lambda: _search_projects(*params)
        )
        items = []
        for project in result.get("hits", []):
            if not project.get("project_id") or not project.get("slug"):
                continue
            items.append({
                "id": project["project_id"], "slug": project["slug"],
                "name": project.get("title") or project["slug"],
                "author": project.get("author", ""), "description": project.get("description", ""),
                "version": "", "thumbnail_url": project.get("icon_url") or "",
                "downloads": int(project.get("downloads") or 0), "updated_at": project.get("date_modified", ""),
                "source_url": f"https://modrinth.com/shader/{project['slug']}", "game_versions": [version],
                "categories": project.get("categories") or [],
            })
        return {"items": items, "total": int(result.get("total_hits") or 0), "page": page, "page_size": page_size}

    @app.get("/api/shaders/library")
    def list_library(
        search: str = Query(default="", max_length=100), page: int = Query(default=1, ge=1, le=10000),
        page_size: int = Query(default=20, ge=1, le=100), user=Depends(current_user),
    ):
        with db.connect() as con:
            con.execute("BEGIN")
            where = "uid=?"
            args = (user["id"],)
            if term := search.strip():
                # Match values, not JSON keys such as "source_url" or "file_path".
                pattern = literal_pattern(term)
                where += """ AND (slug LIKE ? ESCAPE '!' OR filename LIKE ? ESCAPE '!' OR EXISTS (
                    SELECT 1 FROM json_tree(shader_library.metadata_json) AS field
                    WHERE field.type='text' AND field.atom LIKE ? ESCAPE '!'
                ))"""
                args += (pattern, pattern, pattern)
            total = con.execute(f"SELECT count(*) FROM shader_library WHERE {where}", args).fetchone()[0]
            rows = con.execute(f"SELECT * FROM shader_library WHERE {where} ORDER BY downloaded_at DESC LIMIT ? OFFSET ?", args + (page_size, (page-1)*page_size)).fetchall()
            return {"items": [_library_item(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    @app.get("/api/shaders/{project_id}")
    def shader_detail(project_id: str, version: str = Query(default="1.20.1", max_length=16), _user=Depends(current_user)):
        if not PROJECT_ID_RE.fullmatch(project_id) or not GAME_VERSION_RE.fullmatch(version):
            raise HTTPException(422, "项目标识或游戏版本格式无效")
        cache = app.state.resource_cache
        project = cache.json("project", "shader/" + project_id,
                             lambda: _api("project/" + urllib.parse.quote(project_id, safe="")))
        if project.get("project_type") != "shader":
            raise HTTPException(422, "该项目不是 Modrinth 光影包")
        versions = cache.json("versions", f"shader/{project_id}/{version}",
                              lambda: _versions(project_id, version))
        public_versions = []
        for v in versions:
            public_versions.append({
                "id": v.get("id", ""), "version_number": v.get("version_number", ""),
                "game_versions": v.get("game_versions", []), "loaders": v.get("loaders", []),
                "files": [{"filename": f.get("filename", ""), "size": f.get("size", 0), "primary": bool(f.get("primary"))} for f in _version_files(v)],
                "version_type": v.get("version_type", "release"), "date_published": v.get("date_published", ""),
            })
        return {**_public_project(project, versions, version), "versions": public_versions}

    @app.post("/api/shaders/{project_id}/download")
    def download_shader(project_id: str, body: DownloadInput | None = None, version: str = Query(default="1.20.1", max_length=16), user=Depends(current_user)):
        if not PROJECT_ID_RE.fullmatch(project_id) or not GAME_VERSION_RE.fullmatch(version):
            raise HTTPException(422, "项目标识或游戏版本格式无效")
        version_id = body.version_id if body else None
        if version_id and not VERSION_ID_RE.fullmatch(version_id):
            raise HTTPException(422, "版本标识格式无效")
        project = _api("project/" + urllib.parse.quote(project_id, safe=""))
        if project.get("project_type") != "shader":
            raise HTTPException(422, "该项目不是 Modrinth 光影包")
        versions = _versions(project_id, version)
        release = next((v for v in versions if v.get("id") == version_id), None) if version_id else next((v for v in versions if v.get("version_type") == "release"), None)
        if not release:
            raise HTTPException(422, "没有适配所选游戏版本的正式版光影")
        f, filename, url, size, sha1, sha512 = _safe_file(release)
        data = _download(url, size, sha1, sha512)
        root = shader_root / str(user["id"])
        root.mkdir(parents=True, exist_ok=True)
        version_key = release["id"]
        disk_name = f"{project['id']}_{version_key}_{filename}"
        target = root / disk_name
        temp = target.with_suffix(target.suffix + ".part")
        try:
            temp.write_bytes(data)
            os.replace(temp, target)
        except OSError as exc:
            temp.unlink(missing_ok=True)
            raise HTTPException(500, "无法保存光影文件") from exc
        metadata = _public_project(project, versions, version)
        metadata.update(version=release.get("version_number", ""), version_id=version_key,
                        source_url=f"https://modrinth.com/shader/{project['slug']}/version/{version_key}",
                        game_versions=release.get("game_versions", []),
                        file={"path": f"shaderpacks/{filename}", "hashes": {"sha1": sha1, "sha512": sha512}, "downloads": [url], "fileSize": size, "env": {"client": "required", "server": "unsupported"}})
        downloaded_at = datetime.now(timezone.utc).isoformat()
        with db.connect() as con:
            con.execute("INSERT OR REPLACE INTO shader_library(uid,project_id,version_id,slug,metadata_json,file_path,filename,size,sha1,sha512,downloaded_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (user["id"], project["id"], version_key, project["slug"], json.dumps(metadata, ensure_ascii=False), str(target), filename, size, sha1, sha512, downloaded_at))
            row = con.execute("SELECT * FROM shader_library WHERE uid=? AND project_id=? AND version_id=?", (user["id"], project["id"], version_key)).fetchone()
        return {"item": _library_item(row)}

    @app.delete("/api/shaders/library/{project_id}")
    def remove_shader(project_id: str, version_id: str | None = Query(default=None, min_length=3, max_length=64), user=Depends(current_user)):
        if not PROJECT_ID_RE.fullmatch(project_id) or (version_id and not VERSION_ID_RE.fullmatch(version_id)):
            raise HTTPException(422, "项目或版本标识格式无效")
        with db.connect() as con:
            if version_id:
                rows = con.execute("SELECT file_path FROM shader_library WHERE uid=? AND project_id=? AND version_id=?", (user["id"], project_id, version_id)).fetchall()
                con.execute("DELETE FROM shader_library WHERE uid=? AND project_id=? AND version_id=?", (user["id"], project_id, version_id))
            else:
                rows = con.execute("SELECT file_path FROM shader_library WHERE uid=? AND project_id=?", (user["id"], project_id)).fetchall()
                con.execute("DELETE FROM shader_library WHERE uid=? AND project_id=?", (user["id"], project_id))
        for row in rows:
            path = Path(row["file_path"]).resolve()
            if path.parent == (shader_root / str(user["id"])).resolve():
                path.unlink(missing_ok=True)
        return {"deleted": len(rows)}


def catalog(con, uid: int) -> dict[str, dict]:
    """Return downloaded versions in pack-export metadata shape, keyed by stable version slug."""
    rows = con.execute("SELECT * FROM shader_library WHERE uid=? ORDER BY downloaded_at DESC", (uid,)).fetchall()
    catalog = {}
    for row in rows:
        item = json.loads(row["metadata_json"])
        key = f"{row['project_id']}-{row['version_id']}"
        item.update(
            id=row["version_id"], project_id=row["project_id"], slug=key, project_slug=row["slug"],
            title=item.get("name") or item.get("title") or row["slug"], local_path=row["file_path"],
            file_path=row["file_path"],
        )
        catalog[key] = item
    return catalog


def catalog_for_user(db, uid: int) -> dict[str, dict]:
    with db.connect() as con:
        return catalog(con, uid)
