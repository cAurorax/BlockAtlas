"""Run with python -m atlas.tools.log_tui; standalone log lens for BlockAtlas.

Stdlib only.  Reads the launcher's ``blockatlas-launch-*.log``, parses it into
records, and either shows a menu (default) or runs one shot:

    python -m atlas.tools.log_tui                     # interactive menu
    python -m atlas.tools.log_tui --list              # available logs
    python -m atlas.tools.log_tui --local             # rules only
    python -m atlas.tools.log_tui --analyze           # one AI pass
    python -m atlas.tools.log_tui --analyze --json    # machine readable

Model configuration order: --url/--model/--api-key, then the community ``text``
row saved in the app database, then DEEPSEEK_API_KEY / DEEPSEEK_MODEL.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from atlas import log_analysis as la

PAGE = 18
RESET = "\x1b[0m"
DIM = "\x1b[2m"
BOLD = "\x1b[1m"
RED = "\x1b[31m"
YELLOW = "\x1b[33m"
GREEN = "\x1b[32m"
CYAN = "\x1b[36m"
LEVEL_COLOR = {"FATAL": RED, "ERROR": RED, "WARN": YELLOW, "INFO": CYAN, "DEBUG": DIM, "TRACE": DIM}
SEVERITY_COLOR = {"fatal": RED, "error": RED, "warning": YELLOW, "ok": GREEN, "unknown": DIM}


class Ui:
    def __init__(self, color: bool):
        self.color = color

    def paint(self, text: str, *codes: str) -> str:
        if not self.color or not codes:
            return text
        return "".join(codes) + text + RESET

    def rule(self, title: str = "") -> str:
        width = 72
        if not title:
            return self.paint("─" * width, DIM)
        head = f"─ {title} "
        return self.paint(head + "─" * max(0, width - len(head)), DIM)

    def say(self, text: str = "") -> None:
        print(text)


def enable_windows_ansi() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:  # noqa: BLE001 - colour is cosmetic
        return False


# --------------------------------------------------------------------------- #
# Model configuration
# --------------------------------------------------------------------------- #


def _database():
    """The app's Database without importing FastAPI (it lives in backend)."""
    try:
        from backend.db import Database
    except Exception:  # noqa: BLE001 - a bare checkout may lack dependencies
        return None
    try:
        from atlas.server import ROOT
    except Exception:  # noqa: BLE001
        ROOT = Path(__file__).resolve().parent.parent
    data = Path(os.environ.get("ATLAS_DATA") or ROOT / "data").expanduser()
    path = data / "shiguang.db"
    if not path.is_file():
        return None
    return Database(path)


def _community_config(note=None):
    """The community ``text`` row, or ``None`` when unset/unreadable."""
    db = _database()
    if db is None:
        if note:
            note("未找到 shiguang.db，跳过社区配置")
        return None
    try:
        from atlas import ai_settings

        cfg = ai_settings.config(db, "text")
    except Exception as exc:  # noqa: BLE001 - missing table, DPAPI, FastAPI import
        if note:
            note(f"未读取到社区配置：{type(exc).__name__}")
        return None
    if not cfg.enabled:
        if note:
            note("社区配置未启用")
        return None
    return cfg


def _explicit_config(args):
    from types import SimpleNamespace

    key = args.api_key or os.environ.get("DEEPSEEK_API_KEY", "")
    model = args.model or os.environ.get("DEEPSEEK_MODEL", "")
    url = args.url or "https://api.deepseek.com/chat/completions"
    if not (args.url or args.model or args.api_key or (key and model)):
        return None
    return SimpleNamespace(
        model=model,
        url=url,
        key=key,
        enabled=bool(key and model),
        source="cli" if (args.url or args.model or args.api_key) else "env",
    )


def resolve_config(args, note=None):
    """--url/--model/--api-key > database community row > environment."""
    explicit = _explicit_config(args)
    if explicit is not None:
        if not explicit.enabled and note:
            note("命令行模型参数不完整（需要 model 与 key）")
        return explicit
    return _community_config(note)


def config_label(cfg) -> str:
    if cfg is None:
        return "本地模式（未配置文本模型）"
    if not getattr(cfg, "enabled", False):
        return "本地模式（模型未启用）"
    source = {"cli": "命令行", "env": "环境变量", "local": "社区配置", "personal": "个人配置"}.get(
        getattr(cfg, "source", ""), getattr(cfg, "source", "")
    )
    return f"{cfg.model} · {source}"


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def header_line(ui: Ui, path: str, parsed, cfg) -> list[str]:
    stats = {level: parsed.levels.get(level, 0) for level in ("FATAL", "ERROR", "WARN")}
    badges = " ".join(
        ui.paint(f"{level} {count}", LEVEL_COLOR[level]) for level, count in stats.items() if count
    )
    size = Path(path).stat().st_size if Path(path).is_file() else 0
    rows = [
        ui.paint("BlockAtlas · LogLens", BOLD),
        f"日志  {path}",
        f"大小  {size:,} 字节 · {parsed.line_count:,} 行 · {len(parsed.blocks):,} 条记录",
    ]
    if badges:
        rows.append("级别  " + badges)
    rows.append("模型  " + config_label(cfg))
    return rows


def show_overview(ui: Ui, path: str, parsed, evidence) -> None:
    ui.say(ui.rule("概览"))
    for line in header_line(ui, path, parsed, None)[:3]:
        ui.say(line)
    meta = evidence["meta"]
    ui.say("")
    ui.say(f"版本  {meta['minecraft'] or '?'} / {meta['loader'] or '?'} {meta['loader_version'] or ''}")
    ui.say(f"Java  {meta['java'] or '未记录'}")
    ui.say(f"内存  {meta['memory_mb'] or '?'} MB ({meta['memory_mode'] or '?'})")
    ui.say(f"窗口  {meta['window'] or '?'}")
    if meta.get("exit_code") is not None:
        ui.say(f"退出码 {meta['exit_code']}")
    ui.say("")
    ui.say("级别统计：" + "  ".join(f"{k} {v}" for k, v in sorted(parsed.levels.items())))
    if evidence["meta"]["truncated"]:
        ui.say(ui.paint("证据包已截断（错误过多或日志过长）", YELLOW))
    ui.say(f"错误分组 {len(evidence['errors'])} 条 · 记录 {evidence['stats']['error_records']} 条")


def show_groups(ui: Ui, groups: list[dict], level_filter: str = "", keyword: str = "") -> None:
    rows = groups
    if level_filter:
        rows = [row for row in rows if row["level"] == level_filter]
    if keyword:
        needle = keyword.lower()
        rows = [
            row
            for row in rows
            if needle in row["signature"].lower()
            or needle in row["first_line"].lower()
            or any(needle in line.lower() for line in row["stack"])
        ]
    ui.say(ui.rule(f"错误分组 · {len(rows)} 条"))
    if not rows:
        ui.say("没有匹配的错误记录。")
        return
    for index, row in enumerate(rows, start=1):
        level = ui.paint(f"{row['level']:5}", LEVEL_COLOR.get(row["level"], ""))
        count = ui.paint(f"×{row['count']}", DIM) if row["count"] > 1 else ""
        ui.say(f"[{index:2}] {level} 行 {row['first_line_no']:>5}  {count}")
        ui.say(f"     {row['signature'][:100]}")
        if row.get("exception"):
            ui.say(ui.paint(f"     {row['exception']}", DIM))
        if row.get("stack"):
            ui.say(ui.paint("     " + row["stack"][0][:140], DIM))


def show_block(ui: Ui, parsed, start: int, end: int) -> None:
    total = parsed.line_count
    start = max(1, min(start, total or 1))
    end = max(start, min(end, total))
    ui.say(ui.rule(f"日志 {start}-{end} / {total}"))
    for number in range(start, end + 1):
        level = parsed.line_levels.get(number, "")
        code = LEVEL_COLOR.get(level, "")
        mark = f"{level:5}" if level else "     "
        ui.say(ui.paint(f"{number:>5} {mark} ", code) + parsed.lines[number - 1][:400])


def filter_lines(parsed, level: str = "", keyword: str = "") -> list[int]:
    numbers = []
    needle = keyword.lower()
    for number, line in enumerate(parsed.lines, start=1):
        if level and parsed.line_levels.get(number) != level:
            continue
        if needle and needle not in line.lower():
            continue
        numbers.append(number)
    return numbers


def pager(ui: Ui, title: str, lines: list, page: int = PAGE) -> None:
    """Minimal pager: Enter next page, b previous, q quit."""
    if not lines:
        ui.say("没有内容。")
        return
    ui.say(ui.rule(title))
    index = 0
    while index < len(lines):
        chunk = lines[index : index + page]
        for line in chunk:
            ui.say(line)
        index += len(chunk)
        if index >= len(lines):
            ui.say(ui.paint(f"— 已到末尾（共 {len(lines)} 行）—", DIM))
            return
        answer = input(ui.paint(f"[Enter] 下一页 / [b] 上一页 / [q] 返回  ({index}/{len(lines)}) ", DIM)).strip().lower()
        ui.say("")
        if answer == "q":
            return
        if answer == "b":
            index = max(0, index - page * 2)
            continue


def show_diagnosis(ui: Ui, result: dict) -> None:
    colour = SEVERITY_COLOR.get(result["severity"], "")
    ui.say(ui.rule("诊断结果"))
    ui.say(f"模式  {result.get('mode', '')}" + (f" · {result['model']}" if result.get("model") else ""))
    ui.say(f"级别  {ui.paint(result['severity'].upper(), colour)}"
           + (ui.paint("  （仅第一轮结果）", YELLOW) if result.get("partial") else ""))
    ui.say("")
    ui.say(result["summary"])
    if result["causes"]:
        ui.say("")
        for index, cause in enumerate(result["causes"], start=1):
            ui.say(f"{index}. {cause['symptom']}")
            if cause["cause"]:
                ui.say(f"   原因：{cause['cause']}")
            if cause["evidence"]:
                ui.say(ui.paint(f"   证据：{cause['evidence']}", DIM))
    if result["next_steps"]:
        ui.say("")
        ui.say(ui.paint("建议：", BOLD))
        for step in result["next_steps"]:
            ui.say(f"  · {step}")
    followup = result.get("followup") or {}
    if followup.get("results"):
        ui.say("")
        ui.say(ui.paint(f"模型追加查询：执行 {len(followup['results'])} 条", DIM))
        for item in followup["results"]:
            query = item.get("query", {})
            ui.say(ui.paint(f"  {query}", DIM))
    if followup.get("rejected"):
        ui.say(ui.paint(f"被拒绝的查询：{len(followup['rejected'])} 条", DIM))


def show_evidence(ui: Ui, evidence: dict) -> None:
    ui.say(ui.rule("证据包预览"))
    ui.say(ui.paint("以下内容就是发送给模型服务商的全部数据（已脱敏）。", YELLOW))
    ui.say("")
    text = json.dumps(evidence, ensure_ascii=False, indent=2)
    pager(ui, "证据包", text.split("\n"), page=max(PAGE, 30))

# --------------------------------------------------------------------------- #
# Interactive menu
# --------------------------------------------------------------------------- #


def choose_log(ui: Ui, current: str, root) -> str:
    rows = la.list_logs(root)
    if not rows:
        ui.say("没有找到 blockatlas-launch-*.log。")
        return current
    ui.say(ui.rule("选择日志"))
    for index, row in enumerate(rows, start=1):
        mark = "*" if row["path"] == current else " "
        stamp = __import__("datetime").datetime.fromtimestamp(row["mtime"]).strftime("%Y-%m-%d %H:%M")
        ui.say(f"{mark}[{index}] {stamp}  {row['size']:>9,} 字节  {Path(row['path']).name}")
    answer = input("选择编号（回车取消）：").strip()
    if not answer.isdigit() or not 1 <= int(answer) <= len(rows):
        return current
    return rows[int(answer) - 1]["path"]


DEMO_LOG = """=== BlockAtlas launch ===
time=2026-12-02T10:15:00+00:00
version=fabric-loader-0.19.4-1.20.1
username=Steve
memory=4096MB (auto)
window=1920x1080
java={java}
command={java} -Xmx4096M -cp {game}\\.minecraft\\libraries\\fabric-loader.jar net.fabricmc.loader.impl.launch.knot.KnotClient --username Steve --gameDir {game}\\.minecraft

[10:15:01] [main/INFO]: Loading Minecraft 1.20.1 with Fabric Loader 0.19.4
[10:15:01] [main/INFO]: Loading 42 mods: fabric-api 0.92.12, sodium mc1.20.1-0.5.13, jei 15.56.0.205
[10:15:02] [ForkJoinPool-1-worker-1/INFO]: 加载资源包：原版
[10:15:02] [main/INFO]: Searching for mods in {game}\\.minecraft\\mods
[10:15:03] [main/ERROR]: Mixin apply for mod sodium failed
org.spongepowered.asm.mixin.transformer.throwables.InvalidMixinException: Mixin apply failed
    at org.spongepowered.asm.mixin.transformer.MixinApplicatorStandard.apply(MixinApplicatorStandard.java:417)
    at org.spongepowered.asm.mixin.transformer.TargetClassContext.applyMixins(TargetClassContext.java:345)
Caused by: java.lang.NoClassDefFoundError: net/minecraft/client/util/SodiumHooks
    at java.base/java.lang.ClassLoader.loadClass(ClassLoader.java:520)
    at net.caffeinemc.mods.sodium.client.SodiumClientMod.onInitializeClient(SodiumClientMod.java:44)
... 12 more
[10:15:03] [main/WARN]: Mixin config sodium.mixins.json could not be applied
[10:15:04] [Render thread/WARN]: GLFW error 65542: WGL: The driver does not appear to support OpenGL
[10:15:04] [Render thread/ERROR]: Failed to create window
[10:15:05] [main/INFO]: Stopping!
"""


def demo_log_text(root=None) -> str:
    """A realistic failure log with the caller's real paths so redaction is visible."""
    base = Path(root).expanduser() if root else la.root_dir()
    game = str(base)
    java = str(Path(game) / "runtime" / "java-runtime-gamma" / "windows-x64" / "java-runtime-gamma" / "bin" / "java.exe")
    return DEMO_LOG.format(java=java, game=game)


def write_demo(root) -> str:
    """Write the sample log into the normal logs folder and return its path."""
    folder = la.logs_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "blockatlas-launch-20261202-101500.log"
    path.write_text(demo_log_text(root), encoding="utf-8")
    return str(path)


def interactive(ui: Ui, path: str, args) -> int:
    cfg = resolve_config(args, note=lambda msg: ui.say(ui.paint("提示：" + msg, DIM)))
    cache = {"path": path, "parsed": None, "evidence": None}

    def load(target: str):
        text = la.read_log(target)
        parsed = la.parse(text)
        evidence = la.build_evidence(
            text,
            path=target,
            root=args.root,
            parsed=parsed,
            tail_lines=args.lines,
            max_bytes=args.max_bytes,
        )
        cache.update(path=target, parsed=parsed, evidence=evidence)
        return parsed, evidence

    parsed, evidence = load(path)
    ui.say("")
    for line in header_line(ui, path, parsed, cfg):
        ui.say(line)
    ui.say("")

    menu = [
        ("1", "概览与统计"),
        ("2", "错误分组（可按级别/关键字过滤）"),
        ("3", "浏览原始日志（按级别/关键字过滤）"),
        ("4", "预览证据包（将发送给模型的内容）"),
        ("5", "本地规则诊断（无需模型）"),
        ("6", "AI 分析（可自动追加一轮查询）"),
        ("7", "切换日志"),
        ("8", "导出结果到 JSON"),
        ("0", "退出"),
    ]
    last_result = None
    while True:
        ui.say(ui.rule("菜单"))
        for key, label in menu:
            ui.say(f"  [{key}] {label}")
        answer = input("选择操作：").strip()
        try:
            if answer in ("0", "q", "quit"):
                return 0
            if answer == "1":
                show_overview(ui, cache["path"], cache["parsed"], cache["evidence"])
            elif answer == "2":
                level = input("级别过滤（ERROR/WARN/FATAL，回车全部）：").strip().upper()
                keyword = input("关键字（回车不过滤）：").strip()
                show_groups(ui, la.group_errors(cache["parsed"]), level, keyword)
            elif answer == "3":
                level = input("级别过滤（ERROR/WARN/FATAL，回车全部）：").strip().upper()
                keyword = input("关键字（回车不过滤）：").strip()
                numbers = filter_lines(cache["parsed"], level, keyword)
                if not numbers:
                    ui.say("没有匹配的行。")
                else:
                    render = []
                    for number in numbers:
                        lv = cache["parsed"].line_levels.get(number, "")
                        render.append(
                            ui.paint(f"{number:>6} {lv:5} ", LEVEL_COLOR.get(lv, ""))
                            + cache["parsed"].lines[number - 1][:300]
                        )
                    pager(ui, "日志浏览", render)
            elif answer == "4":
                show_evidence(ui, cache["evidence"])
            elif answer == "5":
                last_result = la.local_diagnosis(cache["evidence"])
                show_diagnosis(ui, last_result)
            elif answer == "6":
                if cfg is None or not getattr(cfg, "enabled", False):
                    ui.say(ui.paint("未配置文本模型，改用本地规则诊断。", YELLOW))
                    last_result = la.local_diagnosis(cache["evidence"])
                    show_diagnosis(ui, last_result)
                    continue
                ui.say(ui.paint("正在请求模型（第 1 轮，约 5-20 秒）…", DIM))
                stages = {
                    "round1": lambda: None,
                    "queries": lambda q: ui.say(ui.paint(f"模型请求补充查看：{q}", DIM)),
                    "round2": lambda: ui.say(ui.paint("正在请求模型（第 2 轮）…", DIM)),
                    "fallback": lambda: ui.say(ui.paint("第二轮失败，保留第一轮结论。", YELLOW)),
                }

                def progress(stage, payload=None):
                    handler = stages.get(stage)
                    if handler:
                        handler(payload) if payload is not None else handler()

                last_result = la.analyze(
                    cache["evidence"],
                    cfg,
                    parsed=cache["parsed"],
                    root=args.root,
                    allow_followup=not args.no_followup,
                    timeout=args.timeout,
                    budget=args.budget,
                    progress=progress,
                )
                show_diagnosis(ui, last_result)
            elif answer == "7":
                target = choose_log(ui, cache["path"], args.root)
                if target and target != cache["path"]:
                    parsed, evidence = load(target)
                    ui.say(ui.paint(f"已切换：{target}", GREEN))
                    for line in header_line(ui, target, parsed, cfg):
                        ui.say(line)
            elif answer == "8":
                if not last_result:
                    ui.say("先运行一次诊断（[5] 或 [6]）。")
                    continue
                default = str(Path(cache["path"]).with_suffix(".analysis.json"))
                target = input(f"导出路径（回车 {default}）：").strip() or default
                Path(target).write_text(
                    json.dumps(
                        {"log": cache["path"], "result": last_result, "evidence": cache["evidence"]},
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                ui.say(ui.paint(f"已写入 {target}", GREEN))
            else:
                ui.say("未知操作。")
        except KeyboardInterrupt:
            ui.say("")
            return 0
        except Exception as exc:  # noqa: BLE001 - a broken log must not kill the shell
            ui.say(ui.paint(f"出错：{exc}", RED))


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m atlas.tools.log_tui",
        description="BlockAtlas 启动日志查看与诊断（TUI）",
    )
    parser.add_argument("--log", help="指定日志文件；默认取最新的 blockatlas-launch-*.log")
    parser.add_argument("--root", help="覆盖 ATLAS_MVP_ROOT（Minecraft 根目录）")
    parser.add_argument("--demo", action="store_true", help="生成一份示例崩溃日志（无需安装游戏）")
    parser.add_argument("--list", action="store_true", help="列出可用日志后退出")
    parser.add_argument("--local", action="store_true", help="只做本地规则诊断")
    parser.add_argument("--analyze", action="store_true", help="单次 AI 分析后退出")
    parser.add_argument("--no-followup", action="store_true", help="AI 不允许追加查询轮次")
    parser.add_argument("--json", action="store_true", help="机器可读输出")
    parser.add_argument("--lines", type=int, default=60, help="证据包保留的尾部行数（默认 60）")
    parser.add_argument("--max-bytes", type=int, default=16384, help="证据包字节上限（默认 16384）")
    parser.add_argument("--url", help="覆盖模型服务地址")
    parser.add_argument("--model", help="覆盖模型 ID")
    parser.add_argument("--api-key", help="覆盖 API Key（优先于环境变量）")
    parser.add_argument("--timeout", type=float, default=30.0, help="单次请求超时秒数")
    parser.add_argument("--budget", type=float, default=60.0, help="整次分析总预算秒数")
    parser.add_argument("--no-color", action="store_true", help="关闭 ANSI 颜色")
    return parser


def pick_log(args, ui: Ui) -> str:
    if args.log:
        candidate = Path(args.log).expanduser()
        if not candidate.is_file():
            raise SystemExit(f"日志不存在：{candidate}")
        return str(candidate)
    path = la.latest_log(args.root)
    if not path:
        raise SystemExit(
            "没有找到启动日志。"
            + ("请检查 " + str(la.logs_dir(args.root)))
            + "，或先在游戏里点一次「启动游戏」。"
        )
    return path


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    ui = Ui(color=not args.no_color and enable_windows_ansi())

    if args.demo:
        path = write_demo(args.root)
        print(ui.paint(f"已生成示例日志：{path}", GREEN))
        print(ui.paint("接下来可以运行：", DIM))
        print(f"  python -m atlas.tools.log_tui --local            # 本地规则诊断")
        print(f"  python -m atlas.tools.log_tui                    # 交互菜单")
        print(f"  python -m atlas.tools.log_tui --list             # 列出日志")
        return 0

    if args.list:
        rows = la.list_logs(args.root)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            print("没有找到 blockatlas-launch-*.log")
            return 1
        for row in rows:
            stamp = __import__("datetime").datetime.fromtimestamp(row["mtime"]).strftime("%Y-%m-%d %H:%M")
            print(f"{stamp}  {row['size']:>9,} 字节  {row['path']}")
        return 0

    path = pick_log(args, ui)

    try:
        if args.analyze:
            cfg = resolve_config(args, note=lambda msg: print(f"提示：{msg}", file=sys.stderr))
            if cfg is None or not getattr(cfg, "enabled", False):
                print("未配置可用的文本模型；请使用 --local 或设置 DEEPSEEK_API_KEY/DEEPSEEK_MODEL。", file=sys.stderr)
                return 2
            text = la.read_log(path)
            parsed = la.parse(text)
            evidence = la.build_evidence(
                text,
                path=path,
                root=args.root,
                parsed=parsed,
                tail_lines=args.lines,
                max_bytes=args.max_bytes,
            )
            result = la.analyze(
                evidence,
                cfg,
                parsed=parsed,
                root=args.root,
                allow_followup=not args.no_followup,
                timeout=args.timeout,
                budget=args.budget,
                progress=None if args.json else (lambda stage, payload=None: print(f"[{stage}]", file=sys.stderr)),
            )
            payload = {"log": path, "result": result}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                show_diagnosis(ui, result)
            return 0

        if args.local or not sys.stdin.isatty() or not sys.stdout.isatty():
            text = la.read_log(path)
            parsed = la.parse(text)
            evidence = la.build_evidence(
                text,
                path=path,
                root=args.root,
                parsed=parsed,
                tail_lines=args.lines,
                max_bytes=args.max_bytes,
            )
            result = la.local_diagnosis(evidence)
            if args.json:
                print(json.dumps({"log": path, "result": result, "evidence": evidence}, ensure_ascii=False, indent=2))
            else:
                for line in header_line(ui, path, parsed, resolve_config(args)):
                    print(line)
                print()
                show_diagnosis(ui, result)
            return 0

        return interactive(ui, path, args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - console UX: message, not traceback
        print(f"出错：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
