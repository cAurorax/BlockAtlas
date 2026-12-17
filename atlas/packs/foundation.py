"""Base component supplied by the launcher, independent of player drafts."""
import json
from functools import lru_cache

from atlas.core.paths import DEMO

FABRIC_API = "fabric-api"
FABRIC_PROJECT = "P7dR8mSH"


@lru_cache(maxsize=1)
def _manifests():
    return json.loads((DEMO / "fabric-runtime.json").read_text("utf-8"))


def bundled(entry):
    """Offline metadata for exact files in the bundled catalog, never matched by name."""
    digest = ((entry.get("file") or {}).get("hashes") or {}).get("sha512")
    if not entry.get("fabric") and digest and digest in _manifests():
        return {**entry, "fabric": _manifests()[digest]}
    return entry


@lru_cache(maxsize=1)
def fabric_release():
    """Use the bundled pin even on a split client without a resource database."""
    path = DEMO / "catalog.js"
    catalog = json.loads(path.read_text("utf-8-sig").split(" = ", 1)[1].strip().rstrip(";"))
    entry = dict(catalog[FABRIC_API], slug=FABRIC_API, project_id=FABRIC_PROJECT)
    return bundled(entry)


def editable(state):
    """Detach the runtime from legacy selections without altering published versions."""
    for key in ("mods", "locks"):
        if FABRIC_API in (state.get(key) or ()):
            state[key] = [slug for slug in state[key] if slug != FABRIC_API]
    if FABRIC_API in (state.get("pins") or {}):
        state["pins"] = {k: pin for k, pin in state["pins"].items() if k != FABRIC_API}
    return state
