"""Shared resource and draft access for Atlas features."""

from sqlite3 import Connection
from typing import NoReturn

from fastapi import HTTPException

from . import service as pack_service
from .catalog import allmods
from .rules import prepare_selection


def fail(msg: str) -> NoReturn:
    raise HTTPException(422, msg)


def draft(c: Connection, u) -> dict:
    return pack_service.load_draft(c, u["id"])


def merge_shared(c, u, slugs, label):
    """Merge a friend's shared pack into my draft: same rules as the workbench."""
    pack_service.begin_edit(c, u["id"])
    s = draft(c, u)
    cat = {**allmods(c), **s["pins"]}
    mods = list(s["mods"])
    locks = list(s["locks"])
    changes = []
    for slug in slugs:
        if slug in cat and slug not in mods:
            mods.append(slug)
            changes.append("加入 " + cat[slug]["title"])
    added = prepare_selection(mods, cat)
    changes.extend("补齐依赖 " + cat[dep]["title"] for dep in added)
    if changes:
        s["history"] = pack_service.history_with(s)
        origin = {"label": label, "mods": list(dict.fromkeys(slugs))}
        s.update(
            mods=mods,
            locks=locks,
            origin=origin,
            last="并入「" + label + "」：" + "；".join(changes[:4]),
        )
    else:
        s.update(last="好友分享的组件都已在草稿中")
    pack_service.save_draft(c, u["id"], s)
    return {"mods": s["mods"], "locks": s["locks"], "last": s["last"], "added": changes}
