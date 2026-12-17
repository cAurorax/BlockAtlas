"""Headless checks for the launcher, navigation, co-op, pickup and admin workflows."""
from tests.support.browser import run_browser
from tests.support.installed import fake_runtime


def fixture(app):
    from atlas.launch import routes, spec
    from atlas.resources import shaders

    fake_runtime()

    def check_folder(path):
        assert path == spec.minecraft_dir() / "saves" and path.is_dir()

    # Exercise the real route, never open a window on the person running tests.
    routes._open_folder = check_folder

    # Only remote metadata is simulated. Use the actual selection, dependency,
    # sharing and receipt endpoints in the two players' browser contexts.
    original = app.state.catalog_service.provider.resolve_release

    def release(source, *args, **kwargs):
        if "iris" in source:
            return [{"slug": "iris", "title": "Iris", "version": "1.7", "id": "s5eFLITc",
                     "project_id": "YL57xq9U", "required": ["sodium"], "conflicts": [],
                     "file": {"path": "mods/iris.jar", "hashes": {"sha512": "test"}}}]
        return original(source, *args, **kwargs)

    app.state.catalog_service.provider.resolve_release = release
    shaders.resolve_shader = lambda project: ("sky-v1", {
        "project_id": project, "slug": "sky-v1", "id": "v1", "title": "Sky", "version": "1.0",
        "file": {"path": "shaderpacks/Sky.zip", "hashes": {"sha512": "test"}}})


if __name__ == "__main__":
    run_browser("clients/ui.cjs", prepare=fixture)
