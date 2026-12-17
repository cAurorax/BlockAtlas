"""Run the executable acceptance checks declared in ``docs/user-stories/stories.json``.

Usage::

    python -m tests.integration.quality.verify_stories            # run everything
    python -m tests.integration.quality.verify_stories --list     # list story ids and titles
    python -m tests.integration.quality.verify_stories --only US-004 US-012
    python -m tests.integration.quality.verify_stories --strict   # also fail on uncovered stories

Every run uses a throw-away SQLite database seeded with the demo community, so a
run never touches ``atlas/data`` and always starts from the same state.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from tests.support.paths import ROOT

CATALOG = ROOT / "docs" / "user-stories" / "stories.json"
REPORT = ROOT / "docs" / "user-stories" / "last-report.json"

CREDENTIALS = {
    "alice": ("alice", "Alice123!"),
    "bob": ("bob", "Bob12345!"),
    "carol": ("carol", "Carol123!"),
    "admin": ("admin", "Admin123!"),
    "storytester": ("storytester", "Story12345"),
    "storyviewer": ("storyviewer", "View12345"),
}

_MISSING = object()
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def load_catalog(path: Path = CATALOG) -> dict:
    return json.loads(path.read_text("utf-8"))


def dig(payload, dotted: str):
    """Read ``a.b.0.c`` out of a decoded JSON payload; missing paths raise KeyError."""
    current = payload
    for part in dotted.split("."):
        if isinstance(current, dict):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (IndexError, ValueError):
                return _MISSING
        else:
            return _MISSING
    return current


def fill(value, variables):
    """Replace ``{var}`` placeholders, keeping the captured type for a whole-value match."""
    if isinstance(value, str):
        if value.startswith("{") and value.endswith("}") and _PLACEHOLDER.fullmatch(value):
            key = value[1:-1]
            return variables.get(key, value)
        return _PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), m.group(0))), value)
    if isinstance(value, list):
        return [fill(item, variables) for item in value]
    if isinstance(value, dict):
        return {key: fill(item, variables) for key, item in value.items()}
    return value


class Session:
    """One lazily created authenticated client per actor."""

    def __init__(self, app, actor: str):
        from fastapi.testclient import TestClient

        self.client = TestClient(app)
        self.actor = actor
        if actor != "guest":
            username, password = CREDENTIALS[actor]
            response = self.client.post("/api/auth/login", json={"username": username, "password": password})
            if response.status_code != 200:
                raise RuntimeError(f"账号 {actor} 登录失败：{response.text[:120]}")

    def request(self, method: str, path: str, body=None, params=None):
        if body is None:
            return self.client.request(method, path, params=params)
        return self.client.request(method, path, json=body, params=params)


def run_case(session: Session, case: dict, variables: dict) -> list[str]:
    """Return a list of human-readable failures; empty means the case passed."""
    when = case.get("when") or {}
    then = case.get("then") or {}
    method = str(when.get("method", "GET")).upper()
    path = fill(str(when.get("path", "/")), variables)
    body = fill(when.get("json"), variables)
    params = fill(when.get("params"), variables)
    if "model_reply" in case:
        # Exercise the real interpreter and draft logic without sending a
        # request to a configured provider, even on a developer's machine.
        from atlas.ai import settings as ai_settings

        reply = case["model_reply"]
        cfg = ai_settings.Config("fixture", "", "", reply is not None, "none")
        with (
            patch.object(ai_settings, "player_config", return_value=cfg),
            patch.object(ai_settings, "request_chat", return_value=json.dumps(reply)) as transport,
        ):
            response = session.request(method, path, body, params)
            if transport.called != cfg.enabled:
                return ["模型调用情况与启用状态不符"]
    else:
        response = session.request(method, path, body, params)

    failures: list[str] = []
    expected_status = then.get("status")
    if expected_status is not None and response.status_code != int(expected_status):
        failures.append(f"状态码期望 {expected_status}，实际 {response.status_code}（{response.text[:120]}）")

    try:
        payload = response.json()
    except ValueError:
        payload = None

    for dotted, wanted in (then.get("expect") or {}).items():
        wanted = fill(wanted, variables)
        actual = dig(payload, dotted)
        if actual is _MISSING:
            failures.append(f"缺少字段 {dotted}")
        elif actual != wanted:
            failures.append(f"字段 {dotted} 期望 {wanted!r}，实际 {actual!r}")

    for dotted in then.get("present") or []:
        actual = dig(payload, dotted)
        if actual is _MISSING or actual is None:
            failures.append(f"字段 {dotted} 不存在或为空")

    for dotted, wanted in (then.get("contains") or {}).items():
        wanted = fill(wanted, variables)
        actual = dig(payload, dotted)
        if not isinstance(actual, list):
            failures.append(f"字段 {dotted} 不是列表，无法判断是否包含 {wanted!r}")
        elif wanted not in actual:
            failures.append(f"字段 {dotted} 应包含 {wanted!r}，实际 {actual!r}")

    for dotted, unwanted in (then.get("not_contains") or {}).items():
        unwanted = fill(unwanted, variables)
        actual = dig(payload, dotted)
        if isinstance(actual, list) and unwanted in actual:
            failures.append(f"字段 {dotted} 不应包含 {unwanted!r}，实际 {actual!r}")

    for dotted, floor in (then.get("at_least") or {}).items():
        actual = dig(payload, dotted)
        if actual is _MISSING or not isinstance(actual, (int, float)):
            failures.append(f"字段 {dotted} 不是可比较的数字")
        elif actual < floor:
            failures.append(f"字段 {dotted} 至少应为 {floor}，实际 {actual}")

    if case.get("capture"):
        for name, dotted in case["capture"].items():
            actual = dig(payload, dotted)
            if actual is _MISSING:
                failures.append(f"无法捕获 {name}：响应里没有 {dotted}")
            else:
                variables[name] = actual
    return failures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="运行用户故事验收用例")
    parser.add_argument("--list", action="store_true", help="只列出故事，不执行")
    parser.add_argument("--only", nargs="+", default=None, help="只跑指定故事编号，如 US-004")
    parser.add_argument("--strict", action="store_true", help="没有验收条件的故事也算失败")
    parser.add_argument("--catalog", default=str(CATALOG), help="故事清单路径")
    args = parser.parse_args(argv)

    catalog_path = Path(args.catalog).resolve()
    catalog = load_catalog(catalog_path)
    stories = catalog.get("stories") or []
    if not stories:
        parser.error("故事清单为空")
    if args.only:
        wanted = {item.upper() for item in args.only}
        unknown = wanted.difference(story["id"].upper() for story in stories)
        if unknown:
            parser.error("未找到故事 " + ", ".join(sorted(unknown)) + "，用 --list 查看可选项")
        stories = [story for story in stories if story["id"].upper() in wanted]

    if args.list:
        for story in stories:
            print(
                f"{story['id']}  [{story.get('module', '-'):<9}] {story['title']}"
                f"  ({len(story.get('acceptance') or [])} 条验收)"
            )
        print(
            f"\n共 {len(stories)} 条故事，{sum(len(s.get('acceptance') or []) for s in stories)} 条验收条件。"
        )
        return 0

    started = time.time()
    display_path = catalog_path.relative_to(ROOT) if catalog_path.is_relative_to(ROOT) else catalog_path
    print(f"故事清单：{display_path}")
    print(
        f"本次运行：{len(stories)} 条故事，"
        f"{sum(len(s.get('acceptance') or []) for s in stories)} 条验收条件\n"
    )

    with tempfile.TemporaryDirectory() as directory:
        from atlas.application import create_application
        from atlas.core.demo_data import seed_demo

        os.environ["ATLAS_MVP_ROOT"] = str(Path(directory) / "game")
        app = create_application(Path(directory) / "data")
        seed_demo(app)
        sessions: dict[str, Session] = {}
        variables: dict = {}

        # 预检：接口暴露的故事必须和清单完全一致，否则后面的用例没有意义。
        sessions["alice"] = Session(app, "alice")
        api_view = sessions["alice"].request("GET", "/api/stories").json()
        catalog_total = len(catalog.get("stories") or [])
        if api_view.get("total") != catalog_total:
            print(
                f"预检失败：GET /api/stories 返回 {api_view.get('total')} 条，"
                f"清单里有 {catalog_total} 条，请先修好接口再跑验收。"
            )
            return 2
        failures_total = 0
        cases_total = 0
        report = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "catalog": catalog.get("version"),
            "passed": 0,
            "failed": 0,
            "stories": [],
        }

        for story in stories:
            cases = story.get("acceptance") or []
            story_failures: list[dict] = []
            passed_cases = 0
            print(
                f"\n{story['id']} {story['title']}  ·  {story.get('module', '-')} · "
                f"{story.get('priority', '-')}"
            )
            if not cases:
                print("    ⚠ 没有验收条件（空壳故事）")
                if args.strict:
                    failures_total += 1
                    story_failures.append(
                        {"id": f"{story['id']}.A0", "scenario": "缺少验收条件", "reason": "空壳故事"}
                    )
            for case in cases:
                cases_total += 1
                actor = case.get("actor", "alice")
                try:
                    if actor not in sessions:
                        sessions[actor] = Session(app, actor)
                    reasons = run_case(sessions[actor], case, variables)
                except Exception as exc:  # noqa: BLE001 - a broken case must not abort the run
                    reasons = [f"执行异常：{type(exc).__name__}: {exc}"]
                label = f"{case['id']:<12} {case.get('scenario', '')}"
                if reasons:
                    failures_total += 1
                    print(f"    FAIL {label}")
                    for reason in reasons:
                        print(f"         ↳ {reason}")
                    story_failures.append(
                        {"id": case["id"], "scenario": case.get("scenario", ""), "reasons": reasons}
                    )
                else:
                    passed_cases += 1
                    print(f"    PASS {label}")

            report["stories"].append(
                {
                    "id": story["id"],
                    "title": story["title"],
                    "module": story.get("module"),
                    "priority": story.get("priority"),
                    "passed": passed_cases,
                    "total": len(cases),
                    "failures": story_failures,
                }
            )
            report["passed"] += passed_cases
            report["failed"] += len(story_failures)

        report["duration_seconds"] = round(time.time() - started, 2)
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")

    ok = report["passed"]
    print("\n" + "-" * 64)
    print(f"验收结果：{ok}/{cases_total} 条通过，{failures_total} 项失败（{report['duration_seconds']} 秒）")
    uncovered = [s for s in report["stories"] if s["total"] == 0]
    if uncovered:
        print("空壳故事：" + "、".join(s["id"] for s in uncovered))
    print(f"报告已写入：{REPORT.relative_to(ROOT)}")
    return 0 if failures_total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
