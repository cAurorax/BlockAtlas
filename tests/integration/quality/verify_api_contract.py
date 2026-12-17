"""Check public HTTP coverage and process isolation in all deployment modes."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from tests.support.isolation import test_environment

MODES = ("cloud", "local", "standalone")


def registered_operations(app) -> set[str]:
    """Catch duplicate routes before OpenAPI silently overwrites one of them."""
    registered = set()
    for route in iter_route_contexts(app.routes):
        if not isinstance(route.original_route, APIRoute) or not route.include_in_schema:
            continue
        for method in route.methods:
            key = f"{method} {route.path_format}"
            assert key not in registered, f"Duplicate public route: {key}"
            registered.add(key)
    return registered


def operation_ids(schema: dict) -> dict[str, str]:
    return {
        f"{method.upper()} {path}": operation["operationId"]
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
        if method in {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
    }


def probe(mode: str):
    root = Path(os.environ["ATLAS_DATA"]) / mode
    os.environ.update(ATLAS_DATA=str(root), ATLAS_MVP_ROOT=str(root / "game"))
    from atlas.application import create_application

    assert not root.exists() and "atlas.server" not in sys.modules
    app = create_application(root, mode=mode, cloud_url="https://example.invalid")
    schema = app.openapi()
    result = operation_ids(schema)
    assert registered_operations(app) == set(result), mode
    assert not any(path.startswith("/api/admin/resources/") for path in schema["paths"])
    assert "/api/admin/reports/{rid}/summary" not in schema["paths"]
    if mode != "local":
        assert "POST /api/admin/reports/{rid}/decision" in result
        assert "POST /api/comments/{comment_id}/report" in result
        assert "GET /api/library/search" in result
    assert len(set(result.values())) == len(result), "Duplicate public operationId"
    with TestClient(app, base_url="http://127.0.0.1:18182", client=("127.0.0.1", 12345)) as client:
        response = client.get("/api/system/capabilities")
        assert response.status_code == 200
        assert response.json() == {
            "api_version": 1,
            "mode": mode,
            "local_runtime": mode != "cloud",
            "community": "remote" if mode == "local" else "embedded",
        }
        assert response.headers["X-Atlas-API"] == "1" and response.headers["X-Request-ID"]
        assert "app;dur=" in response.headers["Server-Timing"]
        assert client.get("/openapi.json").json() == schema
        if mode == "cloud":
            for path in ("/api/worlds", "/api/launch/status", "/api/coop"):
                assert client.get(path).status_code == 404
            assert not (root / "game").exists()
            assert (
                not {
                    "atlas.launch.process",
                    "atlas.launch.runtime",
                    "atlas.worlds.routes",
                    "atlas.coop.server",
                }
                & sys.modules.keys()
            )
        if mode == "local":
            assert (
                not {
                    "atlas.ai.settings",
                    "atlas.ai.providers.transport",
                    "atlas.ai.tools.assistant",
                    "backend.main",
                }
                & sys.modules.keys()
            )
            assert client.get("/api/launch/unknown/endpoint").status_code == 404
    (root / "openapi.json").write_text(json.dumps(schema), encoding="utf-8")
    print(f"{mode} {len(result)} operations")


def verify(export: Path | None = None):
    with TemporaryDirectory() as directory:
        schemas = {}
        for mode in MODES:
            root = Path(directory) / mode
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "tests.integration.quality.verify_api_contract",
                    "--probe",
                    mode,
                ],
                env=test_environment(directory),
                check=True,
                timeout=60,
            )
            schemas[mode] = json.loads((root / "openapi.json").read_text("utf-8"))
    operations = {mode: operation_ids(schema) for mode, schema in schemas.items()}
    cloud, local, standalone = (set(operations[m]) for m in MODES)
    assert cloud - standalone == {"GET /api/device/pack"}
    assert local <= standalone
    assert standalone - cloud - local == {"GET /api/pack/health", "POST /api/pack/health/fix"}
    assert cloud & local == {
        "GET /api/system/capabilities",
        "GET /api/resource-cache",
        "GET /api/resource-cache/image",
        "PUT /api/resource-cache",
        "DELETE /api/resource-cache",
    }
    for mode in ("cloud", "local"):
        for key in operations[mode].keys() & standalone:
            assert operations[mode][key] == operations["standalone"][key], key
    if export is not None:
        export.mkdir(parents=True, exist_ok=True)
        for mode, schema in schemas.items():
            content = json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True)
            (export / f"{mode}.json").write_text(content + "\n", encoding="utf-8", newline="\n")
    print(
        f"PASS {len(standalone)} standalone / {len(cloud)} cloud / {len(local)} local operations, imports and boundaries"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--export", type=Path, help="验证通过后按运行模式导出 OpenAPI JSON 的目录")
    actions.add_argument("--probe", choices=MODES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        probe(args.probe)
    else:
        verify(args.export)
