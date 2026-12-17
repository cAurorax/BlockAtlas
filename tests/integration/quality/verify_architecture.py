"""Check Python dependencies without executing product code or importing the ASGI app."""

from __future__ import annotations

import ast
import os
from graphlib import TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

from tests.support.paths import ROOT

ROOT_MODULES = {
    "atlas": {"__init__.py", "application.py", "server.py"},
    "backend": {"__init__.py", "main.py"},
    "desktop": {"__init__.py", "service_entry.py"},
}


def modules():
    for package in (*ROOT_MODULES, "scripts"):
        for directory, children, files in os.walk(ROOT / package):
            children[:] = [d for d in children if d not in {"data", "__pycache__"}]
            for file in sorted(files):
                if file.endswith(".py"):
                    path = Path(directory) / file
                    rel = path.relative_to(ROOT)
                    if package in ROOT_MODULES and len(rel.parts) == 2:
                        assert file in ROOT_MODULES[package], f"Unexpected root module: {rel}"
                    yield ".".join(rel.with_suffix("").parts).removesuffix(".__init__"), path


def imports(tree, package, known):
    # Check deferred imports as well. A function-local import can hide a cycle
    # until a player opens a particular page or uses an optional tool.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                target = f"{base}.{item.name}"
                yield target if target in known else base


def check():
    files = dict(modules())
    graph = {}
    for name, path in files.items():
        package = name if path.stem == "__init__" else name.rpartition(".")[0]
        tree = ast.parse(path.read_text("utf-8-sig"), filename=str(path))
        dependencies = set(imports(tree, package, files))
        for dep in dependencies:
            edge = f"{name} -> {dep}"
            if name == "backend" or name.startswith("backend."):
                assert dep != "atlas" and not dep.startswith("atlas."), edge
            if name.partition(".")[0] in ROOT_MODULES:
                assert dep.partition(".")[0] not in {"tests", "scripts"}, edge
            if dep == "atlas.server":
                assert name in {"scripts.seed", "desktop.service_entry"}, edge
            if dep == "atlas.application" and name.partition(".")[0] in ROOT_MODULES:
                assert name == "atlas.server", edge
            if name.startswith("atlas.ai.recommendations."):
                assert not dep.startswith(("atlas.workbench", "atlas.ai.conversations.engine", "atlas.launch")), edge
            if name.startswith("atlas.launch.downloads."):
                assert not dep.startswith(("atlas.ai", "atlas.workbench", "atlas.launch.runtime")), edge
            if name in {"atlas.ai.tools.guide.indexer", "atlas.launch.downloads.files"}:
                assert dep.partition(".")[0] not in ROOT_MODULES, edge
        graph[name] = dependencies & files.keys()
    list(TopologicalSorter(graph).static_order())
    print(
        f"PASS {len(files)} Python modules, {sum(map(len, graph.values()))} internal imports, no dependency cycles"
    )


if __name__ == "__main__":
    check()
