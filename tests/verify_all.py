"""Run every ``tests.integration.*.verify*`` suite in isolation and print one summary.

Each script gets its own throw-away ``ATLAS_DATA`` directory and its own process,
so one suite cannot leak state (or a crash) into the next.

Usage::

    python -m tests.verify_all                # everything
    python -m tests.verify_all --only verify_stories verify_studio
    python -m tests.verify_all --group quality clients
    python -m tests.verify_all --timeout 300
    python -m tests.verify_all --jobs 3 --require-browser --report test-results/verify.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

if __package__:
    from .support.isolation import test_environment
else:  # Also support running the file directly from the repository root.
    from support.isolation import test_environment

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
INTEGRATION = TESTS / "integration"

# Some Windows machines (restricted ACLs, a security product, or a redirected
# %TEMP%) refuse the temporary file SQLite opens for a large cascading delete.
# The suite then dies with "unable to open database file" although the product
# is fine. Keep every scratch file inside the repository instead, where writing
# is known to work.
SCRATCH = ROOT / ".verify-tmp"

BROWSER_SETUP = "需要 Node 和 Playwright（npm ci），以及 Edge、Chrome 或 Playwright Chromium"


@dataclass(frozen=True)
class Suite:
    module: str
    group: str
    requirement: str


def discover() -> dict[str, Suite]:
    """Read suite requirements without importing application or test code."""
    suites = {}
    for path in sorted(INTEGRATION.rglob("verify*.py")):
        relative = path.relative_to(INTEGRATION).with_suffix("")
        name = path.stem
        module = ".".join(("tests", "integration", *relative.parts))
        if name in suites:
            raise ValueError(f"重复的验证脚本 {name}: {suites[name].module}, {module}")
        group = relative.parts[0] if len(relative.parts) > 1 else "."
        source = path.read_text("utf-8-sig")
        requirement = ""
        if name.endswith("_ui") or "from tests.support.browser import" in source:
            requirement = "browser"
        elif "REQUIRES_NODE = True" in source.splitlines():
            requirement = "node"
        suites[name] = Suite(module, group, requirement)
    return suites


def browser_issue() -> str:
    """Use the same module resolution and browser selection as the suites."""
    node = shutil.which("node")
    if not node:
        return BROWSER_SETUP
    check = subprocess.run(
        [node, "-e", "require.resolve('playwright')"],
        cwd=TESTS / "browser",
        capture_output=True,
        check=False,
    )
    if check.returncode:
        return BROWSER_SETUP
    path = os.environ.get("CHROME_PATH")
    if path and not Path(path).is_file():
        return "CHROME_PATH 指向的浏览器不存在"
    return ""


def failure_detail(stdout, stderr, code):
    # A browser assertion and the story that failed are more useful than a
    # trailing subprocess wrapper or an expected HTTP error in the server log.
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    for line in stdout.splitlines():
        if "↳" in line:
            return line.strip()
    for line in lines:
        if line.startswith(("AssertionError", "Error:", "TimeoutError", "SyntaxError")):
            return line
    if lines:
        return lines[-1]
    return stdout.strip().splitlines()[-1] if stdout.strip() else f"退出码 {code}"


def run_one(name: str, suite: Suite, timeout: int) -> dict:
    started = time.monotonic()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{name}-", dir=SCRATCH) as data_dir:
        env = test_environment(data_dir)
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", suite.module],
                cwd=str(ROOT),
                env=env,
                timeout=timeout,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {
                "name": name,
                "status": "TIMEOUT",
                "seconds": round(time.monotonic() - started, 1),
                "detail": f"超过 {timeout} 秒未结束",
            }
    elapsed = round(time.monotonic() - started, 1)
    output = (proc.stdout or "").strip()
    detail = ""
    for line in reversed(output.splitlines()):
        if line.strip():
            detail = line.strip()
            break
    error_text = proc.stderr or ""
    if proc.returncode == 0:
        return {"name": name, "status": "PASS", "seconds": elapsed, "detail": detail}

    # Browser suites fail for environmental reasons long before they fail for
    # product reasons; say which one it is instead of a red herring.
    if suite.requirement == "browser":
        lowered = error_text.lower()
        if "executable doesn't exist at" in lowered:
            return {"name": name, "status": "SKIP", "seconds": elapsed, "detail": BROWSER_SETUP}

    tail = failure_detail(output, error_text, proc.returncode)
    return {"name": name, "status": "FAIL", "seconds": elapsed, "detail": tail[:180]}


def run_suites(suites, timeout, jobs):
    """Keep Edge work serial even when backend checks are allowed to overlap."""
    browsers = [n for n, s in suites.items() if s.requirement == "browser"]
    issue = browser_issue() if browsers else ""
    node = shutil.which("node")
    output = Lock()

    def run(name):
        reason = issue if name in browsers else ""
        if suites[name].requirement == "node" and not node:
            reason = "需要 Node.js 20 或更高版本"
        if reason:
            result = {"name": name, "status": "SKIP", "seconds": 0.0, "detail": reason}
        else:
            with output:
                print(f"  RUN     {name:<28} ...", flush=True)
            result = run_one(name, suites[name], timeout)
        with output:
            print(
                f"  {result['status']:<7} {name:<28} {result['seconds']:>5.1f}s  {result['detail'][:140]}",
                flush=True,
            )
        return result

    if jobs == 1:
        return [run(name) for name in suites]
    other = [name for name in suites if name not in browsers]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        ui = pool.submit(lambda: [run(name) for name in browsers])
        checks = list(pool.map(run, other)) + ui.result()
    return sorted(checks, key=lambda result: result["name"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="一次跑完所有验证脚本")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--group", nargs="+", help="按领域目录名选择一组或多组验证脚本")
    selection.add_argument("--only", nargs="+", help="只跑指定脚本名（可省略 verify_ 前缀）")
    parser.add_argument("--list", action="store_true", help="列出可用脚本和浏览器需求")
    parser.add_argument("--require-browser", action="store_true", help="所选浏览器或 Node 套件跳过时返回失败")
    parser.add_argument("--timeout", type=int, default=240, help="单个脚本的超时秒数，默认 240")
    parser.add_argument("--jobs", type=int, default=1, help="最多同时运行几组测试，浏览器始终串行")
    parser.add_argument("--report", type=Path, help="另存各套件的状态和耗时为 JSON")
    args = parser.parse_args(argv)

    try:
        suites = discover()
    except ValueError as error:
        parser.error(str(error))
    names = sorted(suites)
    if args.group:
        groups = set(args.group)
        unknown = groups.difference(s.group for s in suites.values())
        if unknown:
            parser.error("未找到验证领域 " + ", ".join(sorted(unknown)) + "，用 --list 查看可选项")
        names = [name for name in names if suites[name].group in groups]
    if args.only:
        aliases = {name.removeprefix("verify_"): name for name in names}
        wanted = {aliases.get(item, item) for item in args.only}
        unknown = wanted.difference(names)
        if unknown:
            parser.error("未找到验证脚本 " + ", ".join(sorted(unknown)) + "，用 --list 查看可选项")
        names = [name for name in names if name in wanted]
    if args.list:
        current = None
        for name in sorted(names, key=lambda n: (suites[n].group, n)):
            suite = suites[name]
            if suite.group != current:
                current = suite.group
                print(f"[{current}]")
            label = f" [{suite.requirement}]" if suite.requirement else ""
            print(f"  {name}{label}")
        return 0
    if args.timeout <= 0:
        parser.error("--timeout 必须为正整数")
    if args.jobs < 1:
        parser.error("--jobs 必须为正整数")
    print(f"BlockAtlas 验证套件：共 {len(names)} 组，单组超时 {args.timeout} 秒，并发 {args.jobs}\n")
    started = time.monotonic()
    results = run_suites({name: suites[name] for name in names}, args.timeout, args.jobs)
    duration = round(time.monotonic() - started, 1)
    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = [r for r in results if r["status"] in {"FAIL", "TIMEOUT"}]
    skipped = [r for r in results if r["status"] == "SKIP"]

    print("\n" + "-" * 72)
    print(f"合计：{passed} 通过 / {len(failed)} 失败 / {len(skipped)} 跳过（共 {len(results)} 个）")
    print(f"总耗时 {duration} 秒")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "passed": passed,
            "failed": len(failed),
            "skipped": len(skipped),
            "seconds": duration,
            "jobs": args.jobs,
            "suites": [
                {
                    "name": r["name"],
                    "group": suites[r["name"]].group,
                    "status": r["status"],
                    "seconds": r["seconds"],
                }
                for r in results
            ],
        }
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in failed:
        print(f"  失败：{item['name']} -> {item['detail']}")
    for item in skipped:
        print(f"  跳过：{item['name']} -> {item['detail']}")
    try:
        SCRATCH.rmdir()  # only succeeds when no suite left files behind
    except OSError:
        pass
    return 1 if failed or (args.require_browser and skipped) else 0


if __name__ == "__main__":
    raise SystemExit(main())
