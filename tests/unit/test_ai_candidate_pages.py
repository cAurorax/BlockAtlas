"""Offline coverage for independent Modrinth cursors and deferred ranking."""
import json
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException

from atlas.ai.recommendations.mods import select_mods
from atlas.ai.recommendations.pool import candidate_page
from atlas.resources import shaders
from atlas.resources.providers import ModrinthProvider
from atlas.workbench.recommendations import recommend


def item(slug):
    return {"slug": slug, "title": slug, "project_id": slug, "project_type": "shader"}


def batch(search, terms, pool, *, shader=False):
    hits, errors = candidate_page(search, terms, [], lambda *args: None, "继续", 3, pool, shader=shader)
    assert len(pool["remaining"]) + len(hits) <= 24
    assert len(hits) <= 6
    return list(hits), errors


@pytest.mark.parametrize("shader", [False, True])
def test_paged_resource_requests_and_queue_roundtrip(shader):
    offsets = []

    def fetch(path):
        query = parse_qs(urlsplit(path).query)
        facets = json.loads(query["facets"][0])
        assert ["categories:iris" if shader else "categories:fabric"] in facets
        assert ["versions:1.20.1"] in facets
        assert query["limit"] == ["12"]
        offset = int(query["offset"][0])
        offsets.append(offset)
        return {"hits": [item(f"sky{i}") for i in range(offset, min(offset + 12, 29))], "total_hits": 29}

    provider = ModrinthProvider(cache=SimpleNamespace(json=lambda kind, key, load: load()))
    search = shaders.search_candidates if shader else provider.search
    pool = {"remaining": [], "terms": [], "seen": []}
    results = []
    with patch.object(shaders, "_api", fetch), patch.object(provider, "_remote", fetch):
        for _ in range(6):
            hits, errors = batch(search, ["sky"], pool, shader=shader)
            assert not errors
            results.extend(hits)
            pool = json.loads(json.dumps(pool))
    assert offsets == [0, 12, 24]
    assert results == [f"sky{i}" for i in range(29)]
    assert not pool["has_more"]


def test_multiple_keywords_consume_only_the_interleaved_prefix():
    terms = ["quest", "boss", "biome", "cave", "empty"]
    empty_calls = []

    def search(term, *, limit, offset=0):
        if term == "empty":
            empty_calls.append(offset)
            return []
        # Duplicates across keyword pages must not create gaps at the 24-hit boundary.
        return [item("common" if i == 0 else f"{term}-{i}") for i in range(offset, min(offset + limit, 15))]

    pool = {"seen": []}
    all_hits = []
    for _ in range(16):
        hits, errors = batch(search, terms, pool)
        assert not errors
        all_hits.extend(hits)
        if not pool["remaining"] and not pool["has_more"]:
            break
    assert empty_calls == [0]
    assert len(all_hits) == len(set(all_hits)) == 57
    assert set(all_hits) == {"common"} | {f"{term}-{i}" for term in terms[:-1] for i in range(1, 15)}


def test_legacy_pool_advances_past_seen_first_page():
    pool = {"terms": ["space"], "seen": [str(i) for i in range(12)], "remaining": []}

    def search(term, *, limit, offset=0):
        return [item(str(i)) for i in range(offset, offset + limit)]

    hits, _ = batch(search, pool["terms"], pool)
    assert hits == [str(i) for i in range(12, 18)]
    assert pool["offsets"] == {"space": 24}


def test_new_conditions_take_priority_and_preserve_the_old_queue():
    calls = []

    def search(term, *, limit, offset=0):
        calls.append((term, offset))
        return [item(f"{term}{i}") for i in range(9)]

    pool = {"seen": []}
    batch(search, ["sky"], pool)
    hits, _ = batch(search, ["low", "sky"], pool)
    assert calls == [("sky", 0), ("low", 0)]
    assert hits == [f"low{i}" for i in range(6)]
    assert pool["terms"] == ["low", "sky"]
    hits, _ = batch(search, pool["terms"], pool)
    assert hits == ["low6", "low7", "low8", "sky6", "sky7", "sky8"]
    assert len(calls) == 2


def test_only_preference_labels_follow_the_corresponding_resource_kind():
    state = {}
    with patch("atlas.workbench.recommendations.select_shaders", return_value=([], "")) as select:
        recommend("recommend_shaders", None, None, "找光影", ["iris"], {}, state, 3, [])
        recommend("next_batch", None, None, "低配，写实，不相关内容", ("shader", ["low"]), {}, state, 3, [])
        recommend("next_batch", None, None, "继续", ("shader", []), {}, state, 3, [])
        assert "轻量" in select.call_args.args[1] and "写实" in select.call_args.args[1]
        assert "不相关内容" not in str(state["_pools"])
        recommend("recommend_shaders", None, None, "找卡通光影", ["cartoon"], {}, state, 3, [])
        assert "轻量" not in select.call_args.args[1]


def test_failed_search_does_not_advance_its_cursor():
    def search(term, *, limit, offset=0):
        if term == "bad":
            raise HTTPException(503, "temporary")
        return [item("demo")]

    pool = {"seen": []}
    hits, errors = batch(search, ["bad", "good"], pool)
    assert hits == ["demo"] and len(errors) == 1
    assert pool["offsets"] == {"bad": 0, "good": None}


def test_transient_mod_checks_defer_unchecked_candidates():
    pool = {"seen": []}
    hits = [item(f"test{i}") for i in range(4)]
    provider = SimpleNamespace(normalize_query=str, search=lambda *a, **kw: hits)
    attempts = [(hits[0], []), HTTPException(502), HTTPException(504)]
    with patch("atlas.ai.recommendations.mods.rank", return_value=[(h["slug"], "理由") for h in hits]), \
            patch("atlas.ai.recommendations.mods.resolve_selection", side_effect=attempts), \
            patch("atlas.ai.recommendations.mods.prepare_selection"):
        choices, notice = select_mods(provider, None, "推荐", ["test"], {}, {"mods": []}, 3, pool=pool)
    assert [entry["slug"] for entry, _, _ in choices] == ["test0"]
    assert "部分" in notice
    assert [entry["slug"] for entry in pool["remaining"]] == ["test3"]


def test_multi_keyword_order_does_not_starve_other_topics():
    def rich(slug, title):
        return {
            "slug": slug,
            "title": title,
            "project_id": slug,
            "description": "Utility mod for Minecraft",
            "categories": ["utility"],
            "downloads": 1000,
        }

    def search(term, *, limit, offset=0):
        if offset:
            return []
        if term == "saturation":
            return [rich("appleskin", "AppleSkin Saturation HUD"), rich("sat-extra", "Saturation Bar")]
        return [rich(f"{term}-chop-{i}", f"Super Tree Chop {i}") for i in range(6)]

    pool = {"seen": []}
    hits, errors = candidate_page(search, ["saturation", "tree", "chop"], [], lambda *args: None, "推荐2个", 2, pool)
    assert not errors
    assert "appleskin" in hits
    assert any(slug.startswith(("tree-", "chop-")) for slug in hits)
