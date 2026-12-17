"""Offline, three-way comparison of frozen pack snapshots."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

from .dependencies.engine import analyze
from .dependencies.engine import errors as dependency_errors
from .foundation import FABRIC_API
from .shaderpacks import find_iris

_FIELDS = {"mod": ("mods", "pins"), "shader": ("shaders", "shader_pins")}


@dataclass
class _Selection:
    """One Mod or shader project, including its exact file selection."""

    pins: dict = field(default_factory=dict)
    locked: bool = False

    @property
    def releases(self):
        # Titles, icons and refreshed download metadata do not change a release.
        return {key: (p.get("id"), p.get("version"), (p.get("file") or {}).get("hashes"))
                for key, p in self.pins.items()}

    @property
    def title(self):
        return next((pin.get("title") or key for key, pin in self.pins.items()), "")

    def label(self, precise=False):
        parts = []
        for key, pin in self.pins.items():
            ref = str(pin.get("id") or key)
            version = str(pin.get("version") or ref)
            if precise:
                hashes = (pin.get("file") or {}).get("hashes") or {}
                digest = hashes.get("sha512") or hashes.get("sha1") or ""
                version = " · ".join(dict.fromkeys(s for s in (version, ref, digest[:10]) if s))
            parts.append(version)
        return "、".join(parts)


def _index(snapshot):
    items = {}
    locks = set(snapshot.get("locks") or [])
    for kind, (keys, pins) in _FIELDS.items():
        catalog = snapshot.get(pins) or {}
        for slug in snapshot.get(keys) or []:
            if kind == "mod" and slug == FABRIC_API:
                continue
            pin = catalog.get(slug) or {}
            # Shader keys include the release ID. Compare their stable project IDs
            # so divergent upgrades become a choice instead of two new archives.
            key = (pin.get("project_id") or slug) if kind == "shader" else slug
            item = items.setdefault((kind, key), _Selection())
            item.pins[slug] = pin
            item.locked = kind == "mod" and slug in locks
    return items


def _labels(a, b):
    left, right = a.label(), b.label()
    if left == right and a.releases != b.releases:
        return a.label(precise=True), b.label(precise=True)
    return left, right


def diff(before, after):
    """Describe changes from before to after, ignoring list order and stale pins."""
    old, new = _index(before), _index(after)
    changes = []
    for kind, key in old | new:
        a, b = old.get((kind, key), _Selection()), new.get((kind, key), _Selection())
        title = b.title or a.title
        if a.releases != b.releases:
            left, right = _labels(a, b)
            changes.append(dict(kind=kind, key=key, title=title, before=left, after=right))
        if a.locked != b.locked:
            changes.append(dict(kind="lock", key=key, title=title,
                                before="已锁定" if a.locked else "", after="已锁定" if b.locked else ""))
    left, right = before.get("pack_tags") or [], after.get("pack_tags") or []
    for tag in dict.fromkeys(left + right):
        if (tag in left) != (tag in right):
            changes.append(dict(kind="tag", key=tag, title=tag,
                                before=tag if tag in left else "", after=tag if tag in right else ""))
    return changes


def validate(snapshot):
    """Validate exactly the selected pins, never replacing them with newer ones."""
    errors = []
    catalog = {}
    for kind, (keys, pins) in _FIELDS.items():
        files = {}
        for slug in snapshot.get(keys) or []:
            if kind == "mod" and slug == FABRIC_API:
                continue
            pin = (snapshot.get(pins) or {}).get(slug)
            if not pin:
                errors.append(f"{slug} 缺少版本信息，请重新添加")
                continue
            if kind == "mod":
                catalog[slug] = pin
            path = ((pin.get("file") or {}).get("path") or "").replace("\\", "/").rsplit("/", 1)[-1]
            if path and files.setdefault(path.casefold(), slug) != slug:
                errors.append(f"{slug} 和 {files[path.casefold()]} 使用了同名文件 {path}")

    errors.extend(row["message"] for row in dependency_errors(analyze(catalog,catalog)))
    if snapshot.get("shaders") and not find_iris(catalog):
        errors.append("光影包缺少 Iris，请先添加 Iris")
    if len(snapshot.get("shaders") or []) > 40:
        errors.append("一个整合包最多支持 40 个光影包")
    if len(snapshot.get("pack_tags") or []) > 5:
        errors.append("一个整合包最多支持 5 个标签")
    return errors


def merge(base, ours, theirs, choices=None):
    """Preview a merge without mutating snapshots. Unresolved rows retain ours."""
    choices = choices or {}
    conflicts, errors = [], []
    result = dict(mods=[], pins={}, shaders=[], shader_pins={}, locks=[], pack_tags=[])

    def choose_source(key, title, left, right):
        if choices.get(key) not in ("ours", "theirs"):
            conflicts.append(dict(key=key, title=title, ours=left, theirs=right))
        return choices.get(key) == "theirs"

    original, target, source = map(_index, (base, ours, theirs))
    for slot in target | source:
        kind, key = slot
        ancestor, a, b = (index.get(slot, _Selection()) for index in (original, target, source))
        start, left, right = ((s.releases, s.locked) for s in (ancestor, a, b))
        chosen = a
        if right != start and right != left:
            if left == start and not a.locked:
                chosen = b
            else:
                title = a.title or b.title
                if a.locked:
                    why = "当前已锁定"
                elif not a.pins or not b.pins:
                    why = "删除与修改冲突"
                elif a.releases == b.releases:
                    why = "锁定状态不同"
                else:
                    why = "版本不同"
                current, incoming = _labels(a, b)
                current = (current or "移除") + (" · 锁定" if a.locked else "")
                incoming = (incoming or "移除") + (" · 锁定" if b.locked else "")
                if choose_source(f"{kind}:{key}", f"{title} · {why}", current, incoming):
                    if a.locked:
                        errors.append(f"{title} 已锁定，请先在当前分支解锁并提交")
                    else:
                        chosen = b
        keys, pins = _FIELDS[kind]
        result[keys].extend(chosen.pins)
        result[pins].update(deepcopy(chosen.pins))
        if chosen.locked:
            result["locks"].append(key)

    # A tag removed on either side stays removed. Do not silently trim a union.
    old, left, right = (s.get("pack_tags") or [] for s in (base, ours, theirs))
    tags = [t for t in dict.fromkeys(left + right) if t not in old or (t in left and t in right)]
    if len(tags) > 5:
        use_source = choose_source("tags", "合并后超过 5 个标签", "、".join(left), "、".join(right))
        tags = list(right if use_source else left)
    result["pack_tags"] = tags
    if not conflicts:
        errors.extend(validate(result))
    return {"snapshot": result, "conflicts": conflicts, "errors": errors}
