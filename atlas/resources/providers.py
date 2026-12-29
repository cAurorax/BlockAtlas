"""Object-oriented online mod provider abstraction and transparent catalog cache."""
from __future__ import annotations

import inspect
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod

from fastapi import HTTPException

from atlas.packs import catalog as pack_catalog
from atlas.packs.catalog import freeze_references as freeze_references
from atlas.packs.dependencies.metadata import modrinth_edges, probe
from atlas.packs.dependencies.solver import solve
from atlas.packs.foundation import FABRIC_API, FABRIC_PROJECT, bundled
from atlas.packs.rules import dependency_matches as dependency_matches
from atlas.packs.rules import prepare_selection
from atlas.packs.rules import validate_versions as validate_versions
from atlas.packs.service import preserve_releases as preserve_releases

from .cache import ResourceCache

SLUG_URL_RE = re.compile(r"(?:https://(?:www\.)?modrinth\.com/mod/)?([A-Za-z0-9_-]{1,80})/?")
JAR_NAME_RE = re.compile(r"[\w.+()\[\] -]+\.jar")


class ModProvider(ABC):
    """Abstract provider interface for searching and resolving mod metadata."""

    def normalize_query(self, raw: str) -> str:
        """Translate or clean user search keywords into a provider-friendly query."""
        return raw.strip()

    def project_info(self, slug: str) -> dict:
        raise HTTPException(404, "暂时没有项目介绍")

    def known_availability(self, slug: str) -> dict:
        return {}

    def release_summary(self, slug: str) -> dict:
        return self.known_availability(slug)

    @abstractmethod
    def search(self, query: str, limit: int = 8, *, offset: int = 0) -> list[dict]:
        """Search compatible client mods from the external repository."""

    def discover(self, category: str = "", limit: int = 12) -> tuple[list[dict], int]:
        """Browse popular compatible client mods from the external repository."""
        return [], 0

    @abstractmethod
    def resolve_release(
        self,
        slug_or_url: str,
        existing: dict[str, dict],
        auto_deps: bool = True,
    ) -> list[dict]:
        """Resolve a target mod release and optionally its missing required dependencies."""


class ModrinthProvider(ModProvider):
    """Modrinth API v2 adapter locked to Minecraft Java 1.20.1 / Fabric."""

    API_BASE = "https://api.modrinth.com/v2/"
    GAME_VERSION = "1.20.1"
    LOADER = "fabric"
    MAX_AUTO_DEPS = 6
    ALLOWED_CATEGORIES = {"optimization", "utility", "adventure", "decoration"}

    def __init__(self, cache: ResourceCache | None = None):
        self.cache = cache or ResourceCache()

    ZH_QUERY_MAP = {
        "连锁伐木": "fallingtree",
        "配方查询": "jei",
        "食物信息": "appleskin",
        "性能优化": "sodium",
        "基础依赖": "fabric-api",
        "小地图": "minimap",
        "世界地图": "world map",
        "地图": "minimap",
        "光影": "iris shaders",
        "光影核心": "iris",
        "模组菜单": "mod menu",
        "方块信息": "jade",
        "显示血量": "jade",
        "血量显示": "jade",
        "信息提示": "jade",
        "物理优化": "lithium",
        "实体优化": "entity culling",
        "望远镜": "zoomify",
        "缩放": "zoomify",
        "动态光源": "lambdynamiclights",
        "背包整理": "inventory profiles",
        "整理背包": "inventory profiles",
        "立体皮肤": "3d skin layers",
        "皮肤": "3d skin",
        "音效": "sound physics",
        "农夫乐事": "farmers delight",
        "机械动力": "create",
        "暮色森林": "the twilight forest",
        "传送石碑": "waystones",
        "传送": "waystones",
        "家具": "furniture",
        "锂": "lithium",
    }

    def normalize_query(self, raw: str) -> str:
        text = raw.strip()
        if not text:
            return ""
        lowered = text.lower()
        if lowered in self.ZH_QUERY_MAP:
            return self.ZH_QUERY_MAP[lowered]
        for zh in sorted(self.ZH_QUERY_MAP, key=len, reverse=True):
            if zh in text:
                return self.ZH_QUERY_MAP[zh]
        cleaned = re.sub(r"(模组|插件|功能|mod)", "", text, flags=re.IGNORECASE).strip()
        return cleaned or text

    def _remote(self, path: str):
        req = urllib.request.Request(
            self.API_BASE + path,
            headers={"User-Agent": "BlockAtlas-CourseDemo/2.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise HTTPException(422, "Modrinth 项目不存在") from exc
            raise HTTPException(502, "Modrinth 在线服务暂不可用，请稍后重试（本地缓存仍可离线使用）") from exc
        except Exception as exc:
            raise HTTPException(502, "Modrinth 在线服务暂不可用，请稍后重试（本地缓存仍可离线使用）") from exc

    def project_info(self, slug: str) -> dict:
        """Read public documentation for a validated Modrinth project only."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
            raise HTTPException(422, "无效的项目标识")
        def fetch():
            item = self._remote("project/" + slug)
            if not isinstance(item, dict) or item.get("project_type") != "mod":
                raise HTTPException(422, "没有找到该 Mod 的资料")
            return item

        return self.cache.json("project", "mod/" + slug, fetch)

    def _version_path(self, slug: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
            raise HTTPException(422, "无效的项目标识")
        query = urllib.parse.urlencode({
            "game_versions": json.dumps([self.GAME_VERSION]),
            "loaders": json.dumps([self.LOADER]),
        })
        return f"project/{slug}/version?" + query

    def _compatible_versions(self, slug: str):
        path = self._version_path(slug)
        return self.cache.json("versions", path, lambda: self._remote(path))

    @staticmethod
    def _summary(versions):
        release = next((v for v in versions if v.get("version_type") == "release"), None)
        best = release or (versions[0] if versions else {})
        return {
            "availability": "release" if release else "preview" if versions else "incompatible",
            "display_version": best.get("version_number", ""),
        }

    def known_availability(self, slug: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug):
            return {}
        versions = self.cache.recent("versions", self._version_path(slug))
        return self._summary(versions) if versions is not None else {}

    def release_summary(self, slug: str) -> dict:
        return self._summary(self._compatible_versions(slug))

    def _dependency_project(self, key):
        # Resolver metadata is short-lived even when a long-lived page is available.
        path = "project/" + urllib.parse.quote(key, safe="")
        return self.cache.json("versions", path, lambda: self._remote(path))

    def _query_modrinth(
        self,
        query: str,
        limit: int,
        category: str = "",
        index: str = "relevance",
        offset: int = 0,
    ) -> tuple[list[dict], int]:
        clean_cat = category.strip().lower()
        if clean_cat not in self.ALLOWED_CATEGORIES:
            clean_cat = ""
        capped = max(1, min(int(limit), 20))
        facets = [
            ["project_type:mod"],
            [f"versions:{self.GAME_VERSION}"],
            [f"categories:{self.LOADER}"],
            # Filter before offset/limit so both total_hits and the page boundary
            # reflect client-compatible projects (including unspecified sides).
            ["client_side!=unsupported"],
        ]
        if clean_cat:
            facets.append([f"categories:{clean_cat}"])
        params = urllib.parse.urlencode(
            {
                "query": query,
                "limit": capped,
                "offset": offset,
                "index": index,
                "facets": json.dumps(facets),
            }
        )
        path = "search?" + params
        data = self.cache.json("search", path, lambda: self._remote(path))
        items = []
        for hit in data.get("hits", []):
            if hit.get("client_side") == "unsupported":
                continue
            slug = hit.get("slug") or hit.get("project_id", "")
            if not slug:
                continue
            items.append(
                {
                    "slug": slug,
                    "title": hit.get("title") or slug,
                    "description": hit.get("description") or "",
                    "icon": hit.get("icon_url") or "",
                    "downloads": int(hit.get("downloads") or 0),
                    "follows": hit.get("follows") if type(hit.get("follows")) is int else None,
                    "author": hit.get("author") or "",
                    "source": f"https://modrinth.com/mod/{slug}",
                    "categories": hit.get("categories") or [],
                }
            )
        total_hits = int(data.get("total_hits") or len(items))
        return items, total_hits

    def search(self, query: str, limit: int = 8, category: str = "", *, offset: int = 0) -> list[dict]:
        translated = self.normalize_query(query)
        if not translated:
            return []
        items, _ = self._query_modrinth(translated, limit, category=category, index="relevance", offset=offset)
        return items

    def discover(self, category: str = "", limit: int = 12) -> tuple[list[dict], int]:
        return self._query_modrinth("", limit, category=category, index="downloads")

    def candidates(self, key, version_id=None):
        project = self._dependency_project(key)
        slug = project["slug"]
        if project.get("project_type") != "mod" or project.get("client_side") == "unsupported":
            raise HTTPException(422, "仅支持客户端可用的 Minecraft Mod")
        versions = self._compatible_versions(slug)
        releases = [
            v
            for v in versions
            if v.get("version_type") == "release" and (not version_id or v.get("id") == version_id)
        ]
        if not releases:
            raise HTTPException(422, f"{slug} 没有适配 {self.GAME_VERSION} / Fabric 的正式版")
        for release in releases[:8]:
            yield self._release(project, release)

    def _release(self, project, release):
        slug = project["slug"]

        def slug_for(ref):
            return FABRIC_API if ref == FABRIC_PROJECT else self._dependency_project(ref)["slug"]

        try:
            edges = modrinth_edges(release, slug_for)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        files = release.get("files") or []
        if not files:
            raise HTTPException(422, "该发布版本没有可导出的主文件")
        primary = next((f for f in files if f.get("primary")), files[0])
        if not JAR_NAME_RE.fullmatch(primary.get("filename", "")) or not primary.get("url", "").startswith(
            "https://cdn.modrinth.com/"
        ):
            raise HTTPException(422, "该发布文件暂不支持导出")

        entry = {
            "slug": slug,
            "project_id": project.get("id", ""),
            "categories": list(
                dict.fromkeys(
                    (project.get("categories") or []) + (project.get("additional_categories") or [])
                )
            ),
            "title": project["title"],
            "description": project.get("description", ""),
            "icon": project.get("icon_url") or "",
            "version": release["version_number"],
            "id": release["id"],
            "source": f"https://modrinth.com/mod/{slug}/version/{release['id']}",
            **edges,
            "file": {
                "path": "mods/" + primary["filename"],
                "hashes": {
                    k: primary["hashes"][k] for k in ("sha1", "sha512") if k in primary.get("hashes", {})
                },
                "downloads": [primary["url"]],
                "fileSize": primary["size"],
                "env": {"client": "required", "server": project.get("server_side", "optional")},
            },
        }
        return self.enrich(entry)

    def enrich(self, entry):
        entry = bundled(entry)
        if entry.get("fabric") and not entry["fabric"].get("partial"):
            return entry
        meta = probe(entry, self.cache)
        return {**entry, "fabric": meta} if meta else entry

    def resolve_release(
        self,
        slug_or_url: str,
        existing: dict[str, dict],
        auto_deps: bool = True,
        *,
        locks=(),
    ) -> list[dict]:
        raw = slug_or_url.strip()
        link_re = re.compile(
            r"https://(?:www\.)?modrinth\.com/mod/([A-Za-z0-9_-]{1,80})"
            r"(?:/version/([A-Za-z0-9_-]{1,80}))?/?"
        )
        match = link_re.fullmatch(raw)
        if match:
            key, version_id = match.groups()
        else:
            key, version_id = raw.removesuffix("/"), None
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key):
                raise HTTPException(422, "请输入 Modrinth 的 Mod 项目链接、版本链接或项目标识")
        first_error = None
        for root in self.candidates(key, version_id):
            slug = root["slug"]
            if slug in locks and existing.get(slug, {}).get("id") != root["id"]:
                first_error = first_error or HTTPException(422, f"{slug} 已锁定，请先解锁。")
                continue
            try:
                chosen = solve(
                    {**existing, slug: root},
                    self.candidates,
                    fixed=[slug],
                    locks=locks,
                    auto=auto_deps,
                    limit=self.MAX_AUTO_DEPS,
                )
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                first_error = first_error or exc
                continue
            changed = [v for k, v in chosen.items() if k != slug and v != existing.get(k)]
            return [*reversed(changed), root]
        raise first_error


def resolve_selection(provider, link, catalog, draft=None):
    """Reuse compatible metadata, resolving missing or mismatched releases online."""
    draft = draft or {}
    selected = {key: catalog[key] for key in draft.get("mods", []) if key in catalog}
    link = link.strip().removesuffix("/")
    cached = next(
        (
            row
            for key, row in catalog.items()
            if link in (key, "https://modrinth.com/mod/" + key, row.get("source"))
        ),
        None,
    )
    protected = set(draft.get("locks", []))
    upgrades = {}
    effective = dict(catalog)
    if isinstance(provider, ModrinthProvider):
        # Legacy pins may predate Fabric metadata. Read only the selected closure.
        queue = [*selected, *([cached["slug"]] if cached else [])]
        seen = set()
        probes = 0
        for key in queue:
            if key in seen or key not in catalog or key == FABRIC_API:
                continue
            seen.add(key)
            row = catalog[key]
            if not row.get("fabric") and probes < 16:
                probes += 1
                refreshed = provider.enrich(row)
                if refreshed != row:
                    upgrades[key] = effective[key] = refreshed
            queue.extend(row.get("required") or [])
        selected = {k: effective[k] for k in selected}
    if cached:
        keys = [*selected, cached["slug"]]
        try:
            prepare_selection(keys, effective)
        except HTTPException:
            from atlas.packs.dependencies.engine import analyze, errors

            issues = errors(analyze(effective, keys))
            if any(i["kind"] == "conflict" and i["constraint"] is None for i in issues) or not isinstance(
                provider, ModrinthProvider
            ):
                raise
        else:
            return effective[cached["slug"]], list(upgrades.values())
    kwargs = {"locks": protected} if "locks" in inspect.signature(provider.resolve_release).parameters else {}
    entries = provider.resolve_release(link, selected, auto_deps=True, **kwargs)
    incoming = {entry["slug"] for entry in entries}
    entries = [v for k, v in upgrades.items() if k in selected and k not in incoming] + entries
    resolved = []
    for entry in entries:
        slug = entry["slug"]
        old = catalog.get(slug)
        if old and old.get("id") == entry.get("id"):
            # Keep curated metadata (e.g. extra declared conflicts, local art)
            # which the online listing does not provide for this same release.
            entry = {**old, **entry}
            entry["conflicts"] = list(
                dict.fromkeys((entry.get("conflicts") or []) + (old.get("conflicts") or []))
            )
            if str(old.get("icon") or "").startswith("/static/"):
                entry["icon"] = old["icon"]
        elif slug in selected and slug in protected:
            raise HTTPException(422, f"{old['title']} 已锁定在 {old['version']}，请先解锁后重试。")
        resolved.append(entry)
    return resolved[-1], resolved


class CatalogService:
    """Application service coordinating external mod providers and local SQLite cache."""

    def __init__(self, provider: ModProvider):
        self.provider = provider

    def list_cached(self, c) -> dict[str, dict]:
        return pack_catalog.allmods(c)

    def save_entries(self, c, entries: list[dict]) -> None:
        pack_catalog.save_entries(c, entries)

    def search_online(self, c, query: str = "", limit: int = 12, category: str = "", offset: int = 0) -> dict:
        cached = self.list_cached(c)
        clean_q = query.strip()
        clean_cat = category.strip().lower()
        if isinstance(self.provider, ModrinthProvider):
            translated = self.provider.normalize_query(clean_q) if clean_q else ""
            raw_hits, total_hits = self.provider._query_modrinth(translated, limit, category=clean_cat, index="relevance" if clean_q else "downloads", offset=offset)
            mode = "search" if clean_q else "discover"
        elif not clean_q:
            raw_hits, total_hits = self.provider.discover(category=clean_cat, limit=limit)
            translated = ""
            mode = "discover"
        else:
            translated = self.provider.normalize_query(clean_q)
            if clean_cat and "category" in inspect.signature(self.provider.search).parameters:
                raw_hits = self.provider.search(clean_q, limit=limit, category=clean_cat)
            else:
                raw_hits = self.provider.search(clean_q, limit=limit)
            total_hits = len(raw_hits)
            mode = "search"
        items = []
        for hit in raw_hits:
            slug = hit["slug"]
            items.append(
                {
                    **hit,
                    **(self.provider.known_availability(slug) if slug not in cached else {}),
                    "cached": slug in cached,
                    "version": cached[slug]["version"] if slug in cached else "",
                }
            )
        return {
            "query": query,
            "translated": translated,
            "category": clean_cat,
            "mode": mode,
            "total_hits": total_hits,
            "offset": offset,
            "provider": "modrinth",
            "items": items,
        }

    def ensure_cached(self, c, slug_or_url: str) -> tuple[dict, list[dict]]:
        return resolve_selection(self.provider, slug_or_url.strip(), self.list_cached(c))

    def search_and_resolve(self, c, term: str) -> tuple[dict, list[dict]]:
        cached = self.list_cached(c)
        clean = term.strip()
        lowered = clean.lower()
        for slug, item in cached.items():
            if lowered in (slug.lower(), item["title"].lower()):
                return resolve_selection(self.provider, slug, cached)
        hits = self.provider.search(clean, limit=5)
        for hit in hits[:3]:
            slug = hit["slug"]
            try:
                return resolve_selection(self.provider, slug, cached)
            except HTTPException as exc:
                if exc.status_code == 422:
                    continue
                raise
        raise HTTPException(422, f"未在 Modrinth 找到适配 1.20.1 / Fabric 的正式版 Mod：{term}")
