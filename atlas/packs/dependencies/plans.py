"""Short-lived, player-bound dependency previews. Clients never submit trusted pins."""

from collections import OrderedDict
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import Depends, HTTPException, Query

from ..catalog import allmods
from ..rules import require_valid
from ..service import begin_edit, history_with, load_draft, packed_draft, save_draft, with_diff
from .engine import analyze, errors
from .solver import solve


class Previews:
    def __init__(self):
        self.pending = OrderedDict()
        self.lock = Lock()

    def offer(self, uid, before, after, entries, changes, extra=None):
        token = token_urlsafe()
        with self.lock:
            while len(self.pending) >= 64:
                self.pending.popitem(last=False)
            self.pending[(uid, token)] = (monotonic() + 300, before, after, entries, extra or {})
        return {"token": token, "changes": changes}

    def take(self, uid, token):
        with self.lock:
            value = self.pending.pop((uid, token), None)
        if not value or monotonic() > value[0]:
            raise HTTPException(409, "预览已失效，请重新解析")
        return value[1:]


def install(app, db, current):
    previews = Previews()
    service = app.state.catalog_service

    @app.post("/api/pack/dependencies/plan")
    def plan(user=Depends(current), keep: str = Query("", max_length=80)):
        uid = user["id"]
        with db.connect() as c:
            before = load_draft(c, uid)
            catalog = allmods(c) | before["pins"]
        if keep and keep not in before["mods"]:
            raise HTTPException(409, "草稿已变化，请重新预览")
        provider = service.provider
        chosen = {}
        for key in before["mods"]:
            if key not in catalog:
                raise HTTPException(422, f"无法识别 {key}，请重新加入")
            entry = catalog[key]
            chosen[key] = provider.enrich(entry) if hasattr(provider, "enrich") else entry
        report = analyze(chosen, chosen)
        result = solve(
            chosen,
            getattr(provider, "candidates", lambda key: ()),
            locks=[*before["locks"], keep],
            repair=True,
        )
        changes = []
        entries = []
        for key, entry in result.items():
            old = catalog.get(key, {})
            if key not in chosen:
                changes.append(f"补齐 {entry['title']} {entry['version']}")
            elif entry.get("id") != old.get("id"):
                changes.append(f"{entry['title']} · {old.get('version')} → {entry['version']}")
            if key not in chosen or entry.get("id") != old.get("id"):
                entries.append(entry)
        offer = {}
        if changes or any(chosen[k] != catalog[k] for k in chosen):
            if not changes:
                changes.append("保存本次读取的依赖声明，保留全部版本")
            previous = {**before, "pins": {s: catalog[s] for s in before["mods"]}}
            after = {
                **before,
                "pins": result,
                "mods": list(result),
                "history": history_with(before, packed_draft(previous)),
                "last": "已应用依赖方案，请同步目录",
            }
            offer = previews.offer(uid, before, after, entries, changes)
        alternatives = [k for k in chosen if not keep and chosen[k].get("id") != result[k].get("id")]
        return {
            **offer,
            "reasons": errors(report),
            "validation": analyze(result, result),
            "alternatives": alternatives,
        }

    @app.post("/api/pack/dependencies/apply")
    def apply(body: dict, user=Depends(current)):
        uid = user["id"]
        before, after, entries, extra = previews.take(uid, str(body.get("token", "")))
        with db.connect() as c:
            begin_edit(c, uid, before)
            catalog = allmods(c) | after["pins"]
            report = require_valid(catalog, after["mods"])
            service.save_entries(c, entries)
            save_draft(c, uid, after)
            return {**with_diff(after), **extra, "validation": report}

    return previews
