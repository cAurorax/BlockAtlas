"""Keep credential isolation and test selection independent of the developer machine."""

import json
import subprocess
import sys

import pytest

from tests import verify_all as suite


def test_environment_drops_live_settings(tmp_path, monkeypatch):
    for key in (
        "ATLAS_CLOUD_URL",
        "BLOCKATLAS_CHAT_TOKEN",
        "DEEPSEEK_MODEL",
        "GEMINI_API_KEY",
        "ATLAS_ALLOW_REMOTE_LAUNCH",
        "PYTHONOPTIMIZE",
    ):
        monkeypatch.setenv(key, "fixture")
    monkeypatch.setenv("ATLAS_DATA", "existing")
    monkeypatch.setenv("ATLAS_MODE", "cloud")
    env = suite.test_environment(str(tmp_path))
    assert "fixture" not in (
        env.get(k)
        for k in (
            "ATLAS_CLOUD_URL",
            "BLOCKATLAS_CHAT_TOKEN",
            "DEEPSEEK_MODEL",
            "GEMINI_API_KEY",
            "ATLAS_ALLOW_REMOTE_LAUNCH",
            "PYTHONOPTIMIZE",
        )
    )
    assert env["ATLAS_MODE"] == "standalone"
    assert env["ATLAS_DATA"] == str(tmp_path)
    assert env["ATLAS_MVP_ROOT"] == str(tmp_path / "game")
    assert env["ATLAS_WIKI_DIR"] == str(tmp_path / "wiki")


def test_missing_edge_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "browser_issue", lambda: "unavailable")
    monkeypatch.setattr(suite, "SCRATCH", tmp_path / "scratch")
    report = tmp_path / "summary.json"
    flags = ["--only", "wiki_ui", "web_shell", "--jobs", "2", "--report", str(report)]
    assert suite.main(flags) == 0
    assert suite.main(flags + ["--require-browser"]) == 1
    data = json.loads(report.read_text("utf-8"))
    assert data["skipped"] == 2 and data["passed"] == 0
    assert {r["name"] for r in data["suites"]} == {"verify_web_shell", "verify_wiki_ui"}
    assert {r["group"] for r in data["suites"]} == {"ai", "clients"}
    assert all("detail" not in r for r in data["suites"])


@pytest.mark.parametrize("args", [["--only", "typo"], ["--jobs", "0"], ["--timeout", "0"]])
def test_invalid_cli_arguments(args):
    with pytest.raises(SystemExit) as exc:
        suite.main(args)
    assert exc.value.code == 2


def test_log_reader_can_run_without_web_dependencies(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-S",
            "-c",
            "from scripts.log_tui import _database; from atlas.launch import log_analysis; "
            "assert _database() is None; assert not log_analysis.list_logs()",
        ],
        env=suite.test_environment(str(tmp_path)),
        cwd=suite.ROOT,
        timeout=10,
    )
    assert result.returncode == 0
    assert not list(tmp_path.iterdir())


def test_package_initializers_cannot_import_product_code_from_core(tmp_path, monkeypatch):
    from tests.integration.quality import verify_architecture

    core = tmp_path / "backend"
    core.mkdir()
    (core / "__init__.py").write_text("def load():\n    from atlas import application\n", "utf-8")
    monkeypatch.setattr(verify_architecture, "ROOT", tmp_path)
    with pytest.raises(AssertionError, match="backend -> atlas"):
        verify_architecture.check()


def test_duplicate_route_cannot_hide_behind_openapi():
    from fastapi import APIRouter, FastAPI

    from tests.integration.quality.verify_api_contract import registered_operations

    app = FastAPI()
    router = APIRouter(prefix="/api")

    @router.get("/read")
    def first():
        return 1

    app.include_router(router)
    assert registered_operations(app) == {"GET /api/read"}

    @app.get("/api/read")
    def second():
        return 2

    with pytest.raises(AssertionError, match="Duplicate public route: GET /api/read"):
        registered_operations(app)


def test_discovery_includes_base_suite_and_excludes_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "INTEGRATION", tmp_path / "integration")
    suite.INTEGRATION.mkdir()
    (tmp_path / "verify_all.py").touch()
    for filename in ("verify.py", "verify_new.py", "__init__.py"):
        (suite.INTEGRATION / filename).touch()
    assert sorted(suite.discover()) == ["verify", "verify_new"]


@pytest.mark.parametrize("dependency", ["tests.support", "scripts.log_tui"])
def test_product_cannot_depend_on_test_or_script_modules(tmp_path, monkeypatch, dependency):
    from tests.integration.quality import verify_architecture

    product = tmp_path / "atlas" / "core"
    product.mkdir(parents=True)
    (product / "feature.py").write_text(f"import {dependency}\n", "utf-8")
    monkeypatch.setattr(verify_architecture, "ROOT", tmp_path)
    with pytest.raises(AssertionError, match="atlas.core.feature -> " + dependency):
        verify_architecture.check()


@pytest.mark.parametrize("package", ["atlas", "backend"])
def test_unexpected_root_modules_are_rejected(tmp_path, monkeypatch, package):
    from tests.integration.quality import verify_architecture

    root = tmp_path / package
    root.mkdir()
    (root / "feature.py").touch()
    monkeypatch.setattr(verify_architecture, "ROOT", tmp_path)
    with pytest.raises(AssertionError, match="Unexpected root module"):
        verify_architecture.check()


def test_application_and_server_entry_points(tmp_path, monkeypatch):
    from tests.integration.quality import verify_architecture

    atlas = tmp_path / "atlas"
    scripts = tmp_path / "scripts"
    atlas.mkdir()
    scripts.mkdir()
    (atlas / "application.py").touch()
    (atlas / "server.py").write_text("from .application import create_application", "utf-8")
    (scripts / "seed.py").write_text("from atlas.server import app", "utf-8")
    smoke = scripts / "smoke.py"
    smoke.write_text("from atlas.application import create_application", "utf-8")
    monkeypatch.setattr(verify_architecture, "ROOT", tmp_path)
    verify_architecture.check()
    smoke.write_text("from atlas import server", "utf-8")
    with pytest.raises(AssertionError, match="scripts.smoke -> atlas.server"):
        verify_architecture.check()


@pytest.fixture
def grouped_suites(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "INTEGRATION", tmp_path)
    monkeypatch.setattr(suite, "SCRATCH", tmp_path / "scratch")
    for filename in ("a/sub/verify_one.py", "b/verify_two.py", "c/verify_three_ui.py"):
        path = tmp_path / filename
        path.parent.mkdir(parents=True)
        path.touch()
    return tmp_path


@pytest.mark.parametrize("args", [["--group", "a", "b"], ["--only", "one", "verify_two"]])
def test_selection_runs_nested_modules(grouped_suites, monkeypatch, args):
    modules = []

    def run(command, **kwargs):
        modules.append(command[-1])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    assert suite.main(args) == 0
    assert modules == ["tests.integration.a.sub.verify_one", "tests.integration.b.verify_two"]


def test_group_list(grouped_suites, capsys):
    assert suite.main(["--group", "a", "c", "--list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "[a]",
        "  verify_one",
        "[c]",
        "  verify_three_ui [browser]",
    ]


def test_duplicate_module_names(grouped_suites, capsys):
    (grouped_suites / "b/verify_one.py").touch()
    with pytest.raises(SystemExit) as exc:
        suite.main(["--list"])
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "a.sub.verify_one" in error and "b.verify_one" in error


@pytest.mark.parametrize("args", [["--group", "missing"], ["--group", "a", "--only", "one"]])
def test_invalid_groups(grouped_suites, args):
    with pytest.raises(SystemExit) as exc:
        suite.main(args)
    assert exc.value.code == 2
