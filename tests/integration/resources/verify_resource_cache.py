"""Exercise both cache tiers and time cold and warm views in an isolated browser."""
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from atlas.resources.cache import MB, Content, ResourceCache
from tests.support.browser import run_browser
from tests.support.paths import ROOT


def checks(folder):
    cache = ResourceCache(folder / "public.sqlite3")
    assert cache.stats()["limit_mb"] == 300
    cache.resize(1)
    image = Content(b"x" * 400000, "image/png")

    def load():
        return image

    def offline():
        raise AssertionError("unexpected upstream request")

    for name in "aba":
        cache.get("icon", name, load)
    cache.get("icon", "c", load)
    assert cache.stats()["used_bytes"] == 800000
    restarted = ResourceCache(cache.path)
    assert restarted.stats()["limit_mb"] == 1
    for name in "ac":
        assert restarted.get("icon", name, offline) == image
    assert restarted.stats()["disk_hits"] == 2
    assert restarted.get("icon", "b", lambda: Content(b"new")).data == b"new"
    restarted.get("preview", "big", lambda: Content(b"x" * (MB + 1)))
    assert restarted.stats()["used_bytes"] <= MB
    restarted.ttl["versions"] = 0
    for n in range(2):
        assert restarted.json("versions", "mod", lambda: [n]) == [n]
    restarted.json("project", "mod", lambda: "cached")
    restarted.ttl["project"] = 0
    release, started = Event(), Event()

    def slow():
        started.set()
        assert release.wait(5)
        return "updated"

    assert restarted.json("project", "mod", slow) == "cached"
    assert started.wait(2)
    assert restarted.json("project", "mod", offline) == "cached"
    restarted.ttl["project"] = 3600
    release.set()
    end = time.monotonic() + 3
    while not restarted.stats()["refreshes"] and time.monotonic() < end:
        time.sleep(.01)
    assert restarted.json("project", "mod", offline) == "updated"
    started.clear()
    release.clear()
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(restarted.json, "search", "same", slow) for _ in range(3)]
        assert started.wait(2)
        end = time.monotonic() + 2
        while restarted._metrics["joined"] < 2 and time.monotonic() < end:
            time.sleep(.01)
        assert restarted._metrics["joined"] == 2
        restarted.clear()
        release.set()
        assert all(job.result() == "updated" for job in jobs)
    assert restarted.stats()["used_bytes"] == 0


def fixture(app):
    from atlas.resources import cache_routes as resource_cache_routes

    cdn = "https://cdn.modrinth.com/data/example/"
    project = {
        "project_type": "mod", "slug": "test-library", "title": "Test Library",
        "description": "Cache test", "body": "## Details\n\n![Logo](" + cdn + "logo.png)",
        "icon_url": cdn + "icon.png", "gallery": [{"url": cdn + "scene.png"}],
    }
    image = (ROOT / "frontend/vanilla/item/book.png").read_bytes()

    def remote(path):
        time.sleep(.18)
        if path.startswith("search?"):
            return {"hits": [project], "total_hits": 1}
        if path == "project/test-library":
            return project
        if path.startswith("project/test-library/version?"):
            return [{"version_type": "release", "version_number": "1.2.3", "dependencies": []}]
        raise AssertionError(path)

    def download(url):
        assert url.startswith(cdn)
        time.sleep(.18)
        return Content(image, "image/png")

    app.state.catalog_service.provider._remote = remote
    resource_cache_routes.download_image = download


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        checks(Path(tmp))
    run_browser("resources/resource-cache.cjs", prepare=fixture)
