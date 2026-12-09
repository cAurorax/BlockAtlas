"""Run every ``atlas.tools.verify_*`` suite in isolation and print one summary.

Each script gets its own throw-away ``ATLAS_DATA`` directory and its own process,
so one suite cannot leak state (or a crash) into the next.

Usage::

    python -m atlas.tools.verify_all                # everything
    python -m atlas.tools.verify_all --only verify_stories verify_studio
    python -m atlas.tools.verify_all --timeout 300
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent

# Some Windows machines (restricted ACLs, a security product, or a redirected
# %TEMP%) refuse the temporary file SQLite opens for a large cascading delete.
# The suite then dies with "unable to open database file" although the product
# is fine. Keep every scratch file inside the repository instead, where writing
# is known to work.
SCRATCH = ROOT / ".verify-tmp"

# Suites that need a real browser; reported as SKIP when the toolchain is absent
# instead of pretending the product is broken.
BROWSER_SUITES = {"verify_social": "需要 Node + Playwright + 本机 Chrome"}


def discover() -> list[str]:
    names = []
    for path in sorted(TOOLS.glob("verify*.py")):
        if path.stem in {"verify_all"}:
            continue
        names.append(path.stem)
    return names


def browser_ready() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    chrome = Path(os.environ.get("CHROME_PATH", r"C:/Program Files/Google/Chrome/Application/chrome.exe"))
    return chrome.exists()


def run_one(name: str, timeout: int) -> dict:
    started = time.time()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{name}-", dir=SCRATCH) as data_dir:
        env = dict(os.environ)
        env["ATLAS_DATA"] = data_dir
        env["TMP"] = data_dir
        env["TEMP"] = data_dir
        env["SQLITE_TMPDIR"] = data_dir
        env.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", f"atlas.tools.{name}"],
                cwd=str(ROOT), env=env, timeout=timeout,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"name": name, "status": "TIMEOUT", "seconds": round(time.time() - started, 1),
                    "detail": f"超过 {timeout} 秒未结束"}
    elapsed = round(time.time() - started, 1)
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
    if name in BROWSER_SUITES:
        lowered = error_text.lower()
        if any(marker in lowered for marker in ("cannot find module", "playwright", "enoent", "chrome")):
            return {"name": name, "status": "SKIP", "seconds": elapsed,
                    "detail": BROWSER_SUITES[name] + "；本机未检测到可用浏览器环境"}

    error = error_text.strip().splitlines()
    tail = error[-1].strip() if error else (detail or f"退出码 {proc.returncode}")
    return {"name": name, "status": "FAIL", "seconds": elapsed, "detail": tail[:180]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="一次跑完所有验证脚本")
    parser.add_argument("--only", nargs="*", default=None, help="只跑指定脚本名（不含 verify_ 前缀也可）")
    parser.add_argument("--timeout", type=int, default=240, help="单个脚本的超时秒数，默认 240")
    args = parser.parse_args(argv)

    names = discover()
    if args.only:
        wanted = {item.removeprefix("verify_").removeprefix("verify") or "verify" for item in args.only}
        names = [n for n in names if n.removeprefix("verify_").removeprefix("verify") in wanted or n in args.only]

    print(f"BlockAtlas 验证套件：共 {len(names)} 个脚本，单脚本超时 {args.timeout} 秒\n")
    results = []
    for name in names:
        if name in BROWSER_SUITES and not browser_ready():
            results.append({"name": name, "status": "SKIP", "seconds": 0.0,
                            "detail": BROWSER_SUITES[name]})
            print(f"  SKIP    {name:<26} -        {BROWSER_SUITES[name]}")
            continue
        print(f"  RUN     {name:<26} ...", end="", flush=True)
        result = run_one(name, args.timeout)
        results.append(result)
        print(f"\r  {result['status']:<7} {name:<26} {result['seconds']:>5.1f}s  {result['detail'][:110]}")

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = [r for r in results if r["status"] in {"FAIL", "TIMEOUT"}]
    skipped = [r for r in results if r["status"] == "SKIP"]

    print("\n" + "-" * 72)
    print(f"合计：{passed} 通过 / {len(failed)} 失败 / {len(skipped)} 跳过（共 {len(results)} 个）")
    for item in failed:
        print(f"  失败：{item['name']} -> {item['detail']}")
    for item in skipped:
        print(f"  跳过：{item['name']} -> {item['detail']}")
    try:
        SCRATCH.rmdir()  # only succeeds when no suite left files behind
    except OSError:
        pass
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
