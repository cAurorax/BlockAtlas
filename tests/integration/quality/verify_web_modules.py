"""Check relative imports, exports, dependency cycles and assets without running the app."""

import ast
import posixpath
import re
import subprocess

from tests.support.paths import BROWSER, TESTS

REQUIRES_NODE = True


def check_browser_entries() -> None:
    """Each Node script must be reachable from a suite or a relative require."""
    files = {path.relative_to(BROWSER).as_posix(): path for path in BROWSER.rglob("*.cjs")}
    pending = []
    for suite in (TESTS / "integration").rglob("verify*.py"):
        tree = ast.parse(suite.read_text("utf-8-sig"))
        pending.extend(
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.fullmatch(r"[\w/-]+\.cjs", node.value)
        )
    visited = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        assert name in files, f"Browser script missing: {name}"
        visited.add(name)
        source = files[name].read_text("utf-8-sig")
        for ref in re.findall(r"""require\(\s*["'](\.\.?/[^"']+\.cjs)["']\s*\)""", source):
            pending.append(posixpath.normpath(posixpath.join(posixpath.dirname(name), ref)))
    assert visited == files.keys(), f"Unreferenced browser scripts: {sorted(files.keys() - visited)}"


if __name__ == "__main__":
    check_browser_entries()
    script = BROWSER / "clients/web-modules.cjs"
    subprocess.run(["node", "--experimental-vm-modules", str(script)], check=True, timeout=30)
