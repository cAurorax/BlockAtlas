"""Offline shader API contracts with real routing, caching and local storage."""

import hashlib
import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from atlas.resources import shaders
from atlas.resources.cache import ResourceCache
from backend.database.connection import Database

BASE = "/api/shaders"
PROJECT = {
    "project_type": "shader",
    "id": "Sky123",
    "slug": "sky",
    "title": "星空",
    "categories": ["iris"],
    "additional_categories": ["low"],
}
DATA = b"offline shader"
URL = "https://cdn.modrinth.com/data/Sky123/sky.zip"


def release(key, loader="iris", kind="release"):
    return {
        "id": key,
        "version_number": key,
        "version_type": kind,
        "loaders": [loader],
        "game_versions": ["1.20.1"],
        "files": [
            {
                "filename": "sky.zip",
                "url": URL,
                "primary": True,
                "size": len(DATA),
                "hashes": {
                    "sha1": hashlib.sha1(DATA).hexdigest(),
                    "sha512": hashlib.sha512(DATA).hexdigest(),
                },
            }
        ],
    }


def response(value):
    return io.BytesIO(json.dumps(value).encode())


def archive(content=DATA):
    stream = io.BytesIO(content)
    stream.geturl = lambda: URL
    stream.headers = {"Content-Length": str(len(content))}
    return stream


@pytest.fixture
def upstream(monkeypatch):
    opener = Mock()
    opener.open.side_effect = lambda *args, **kwargs: pytest.fail("Unexpected external request")
    monkeypatch.setattr(shaders.urllib.request, "build_opener", lambda *handlers: opener)
    return opener.open


@pytest.fixture
def client(tmp_path, upstream):
    app = FastAPI()
    db = app.state.db = Database(tmp_path / "library.db")
    with db.connect() as con:
        con.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO users VALUES (1),(2)")
    app.state.resource_cache = ResourceCache(tmp_path / "cache.db")
    app.state.uid = 1
    shaders.install(app, db, lambda: {"id": app.state.uid})
    with TestClient(app) as session:
        yield session


def test_search_filters_pagination_and_cache(client, upstream):
    hit = {"project_id": "Sky123", "slug": "sky", "categories": ["low"]}
    upstream.side_effect = [
        response({"hits": [hit, {"slug": "invalid"}], "total_hits": 8}),
        response({"hits": [], "total_hits": 8}),
    ]
    params = dict(search="  夜 & 日 ", version="1.21", category="low", sort="downloads", page=2, page_size=3)
    page = client.get(BASE, params=params).json()
    assert (page["total"], page["page"], page["page_size"]) == (8, 2, 3)
    assert [item["id"] for item in page["items"]] == ["Sky123"]
    item = page["items"][0]
    assert item["name"] == "sky" and item["game_versions"] == ["1.21"]
    assert item["source_url"] == "https://modrinth.com/shader/sky"
    assert client.get(BASE, params=params).json() == page
    assert client.get(BASE, params={**params, "page": 4}).json()["items"] == []
    requests = [urlsplit(call.args[0].full_url) for call in upstream.call_args_list]
    assert [parse_qs(req.query)["offset"] for req in requests] == [["3"], ["9"]]
    assert requests[0].path == "/v2/search"
    query = parse_qs(requests[0].query)
    assert (query["query"], query["index"], query["limit"]) == (["夜 & 日"], ["downloads"], ["3"])
    assert json.loads(query["facets"][0]) == [["project_type:shader"], ["versions:1.21"], ["categories:low"]]


@pytest.mark.parametrize(
    "params",
    [{"page": 0}, {"page_size": 51}, {"sort": "random"}, {"category": "fabric"}, {"version": "latest"}],
)
def test_invalid_search_stays_local(client, upstream, params):
    assert client.get(BASE, params=params).status_code == 422
    upstream.assert_not_called()


def test_detail_separates_game_versions_and_hides_download_credentials(client, upstream):
    upstream.side_effect = [
        response(PROJECT),
        response([None, release("preview", kind="beta"), release("stable")]),
        response([]),
    ]
    detail = client.get(BASE + "/Sky123").json()
    assert detail["version"] == "stable"
    assert [v["id"] for v in detail["versions"]] == ["preview", "stable"]
    assert detail["versions"][1]["files"] == [{"filename": "sky.zip", "size": len(DATA), "primary": True}]
    other = client.get(BASE + "/Sky123?version=1.21").json()
    assert other["versions"] == [] and other["version"] == ""
    assert upstream.call_count == 3
    query = parse_qs(urlsplit(upstream.call_args.args[0].full_url).query)
    assert json.loads(query["game_versions"][0]) == ["1.21"]


@pytest.mark.parametrize(
    "requested,expected", [(None, "new"), ("old", "old"), ("opt", None), ("beta", None), ("unknown", None)]
)
def test_pack_resolution_requires_iris_release_even_when_pinned(upstream, requested, expected):
    versions = [release("beta", kind="beta"), release("opt", "optifine"), release("new"), release("old")]
    upstream.side_effect = [response(PROJECT), response(versions)]
    if not expected:
        with pytest.raises(HTTPException) as error:
            shaders.resolve_shader("Sky123", requested)
        assert error.value.status_code == 422
        return
    key, item = shaders.resolve_shader("Sky123", requested)
    assert key == f"Sky123-{expected}" and item["version"] == expected
    assert item["file"]["path"] == "shaderpacks/sky.zip"


@pytest.mark.parametrize(
    "error,status",
    [
        (HTTPError("", 404, "missing", {}, None), 404),
        (HTTPError("", 429, "busy", {}, None), 502),
        (TimeoutError(), 502),
        (io.BytesIO(b"not json"), 502),
    ],
)
def test_upstream_failures(client, upstream, error, status):
    upstream.side_effect = [error]
    assert client.get(BASE + "/Sky123").status_code == status


def test_bookmarks_are_private_and_removable_offline(client, upstream):
    upstream.side_effect = [response(PROJECT)]
    path = BASE + "/bookmarks"
    saved = client.put(path + "/Sky123").json()
    assert saved["saved"] and saved["item"]["categories"] == ["iris", "low"]
    client.app.state.uid = 2
    assert client.get(path).json() == []
    client.app.state.uid = 1
    assert client.get(path).json() == [saved["item"]]
    assert client.put(path + "/Sky123").json() == {"saved": False}
    assert client.get(path).json() == []
    upstream.assert_called_once()


def test_local_versions_search_paging_and_removal(client, upstream):
    versions = [release("new"), release("old")]
    upstream.side_effect = [
        result for _ in versions for result in (response(PROJECT), response(versions), archive())
    ]
    path = BASE + "/Sky123/download"
    assert client.post(path, json={"version_id": "old"}).json()["item"]["version_id"] == "old"
    assert client.post(path).json()["item"]["version_id"] == "new"
    library = BASE + "/library"
    pages = [
        client.get(library, params={"page": n, "page_size": 1, "search": " 星空 "}).json() for n in (1, 2)
    ]
    assert all(page["total"] == 2 for page in pages)
    assert {page["items"][0]["version_id"] for page in pages} == {"new", "old"}
    assert client.get(library + "?search=missing").json()["total"] == 0
    client.app.state.uid = 2
    assert client.delete(library + "/Sky123").json() == {"deleted": 0}
    client.app.state.uid = 1
    assert client.delete(library + "/Sky123?version_id=old").json() == {"deleted": 1}
    catalog = shaders.catalog_for_user(client.app.state.db, 1)
    assert list(catalog) == ["Sky123-new"]
    root = client.app.state.shader_root / "1"
    assert [p.read_bytes() for p in root.iterdir()] == [DATA]
    assert client.delete(library + "/Sky123").json() == {"deleted": 1}
    assert not list(root.iterdir())


@pytest.mark.parametrize("content", [b"short", b"x" * len(DATA)])
def test_failed_integrity_check_leaves_no_library_entry(client, upstream, content):
    upstream.side_effect = [response(PROJECT), response([release("new")]), archive(content)]
    assert client.post(BASE + "/Sky123/download").status_code == 502
    assert client.get(BASE + "/library").json()["total"] == 0
    assert not list(client.app.state.shader_root.rglob("*.zip"))


@pytest.mark.parametrize("term", ["%", "_"])
def test_local_search_treats_wildcards_as_text(client, upstream, term):
    projects = [PROJECT, dict(PROJECT, id="Sun456", slug="sun", title=f"Sun{term}Light")]
    upstream.side_effect = [
        result
        for project in projects
        for result in (response(project), response([release("new")]), archive())
    ]
    for project in projects:
        assert client.post(f"{BASE}/{project['id']}/download").status_code == 200
    result = client.get(BASE + "/library", params={"search": term}).json()
    assert result["total"] == 1
    assert [item["project_id"] for item in result["items"]] == ["Sun456"]


def test_broken_file_records_do_not_hide_a_valid_primary(client, upstream):
    version = release("new")
    version["files"].insert(0, None)
    upstream.side_effect = [response(PROJECT), response([version])]
    detail = client.get(BASE + "/Sky123").json()
    assert [file["filename"] for file in detail["versions"][0]["files"]] == ["sky.zip"]
    assert shaders._safe_file(version)[1] == "sky.zip"


def test_no_valid_file_or_unsafe_primary_is_rejected():
    valid = release("new")["files"][0]
    fallback = dict(valid, primary=False)
    unsafe = dict(valid, filename="../outside.zip")
    for files in ([None], [None, fallback, unsafe]):
        with pytest.raises(HTTPException) as error:
            shaders._safe_file({"files": files})
        assert error.value.status_code == 422


def test_unknown_slug_falls_back_to_exact_title_only(upstream):
    hits = [
        {"project_id": "Sun456", "slug": "sky-plus", "title": "Sky Plus"},
        {"project_id": "Sky123", "slug": "sky-classic", "title": "Sky Shaders"},
    ]
    upstream.side_effect = [
        HTTPError("", 404, "missing", {}, None),
        response({"hits": hits}),
        response(PROJECT),
        response([release("new")]),
    ]
    assert shaders.resolve_shader_name("Sky")[0] == "Sky123-new"
    requests = [urlsplit(call.args[0].full_url) for call in upstream.call_args_list]
    assert requests[2].path == "/v2/project/Sky123"


def test_slug_lookup_outage_does_not_trigger_alternate_search(upstream):
    upstream.side_effect = [TimeoutError()]
    with pytest.raises(HTTPException) as error:
        shaders.resolve_shader_name("Sky")
    assert error.value.status_code == 502
    upstream.assert_called_once()


@pytest.mark.parametrize(
    "change, status",
    [
        ({"filename": "NUL.zip"}, 422),
        ({"filename": "sky.exe"}, 422),
        ({"url": "https://example.invalid/sky.zip"}, 422),
        ({"hashes": {"sha1": "a" * 40}}, 422),
        ({"size": shaders.MAX_DOWNLOAD + 1}, 413),
    ],
)
def test_unsafe_metadata_stops_before_download(client, upstream, change, status):
    version = release("new")
    version["files"][0].update(change)
    upstream.side_effect = [response(PROJECT), response([version])]
    assert client.post(BASE + "/Sky123/download").status_code == status
    assert upstream.call_count == 2
