"""Loopback development server. The optional model credential is process-local."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from atlas.core.paths import PROJECT_ROOT as BASE


def use_opencode_go():
    """Read only the active OpenCode Go credential into this server process."""
    from atlas.ai import settings as ai_settings

    cli = shutil.which("opencode.cmd" if os.name == "nt" else "opencode") or shutil.which("opencode")
    if not cli:
        raise RuntimeError("未找到 OpenCode CLI。")
    try:
        result = subprocess.run(
            [cli, "auth", "export", "opencode-go"], capture_output=True, check=True,
            timeout=15, stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        records = json.loads(result.stdout)
        key = next(row["value"]["key"] for row in records
                   if row["integrationID"] == "opencode-go" and row["active"] is True)
        if not isinstance(key, str) or not key.strip():
            raise ValueError()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, StopIteration):
        raise RuntimeError("请先在 OpenCode CLI 登录并激活 OpenCode Go。") from None
    ai_settings.development_defaults["text"] = ai_settings.Config(
        "deepseek-v4.1-flash", ai_settings.OPENCODE_GO, key, True, "env"
    )


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="启动方块工坊本地开发服务")
    parser.add_argument("--opencode-go", action="store_true",
                        help="使用当前 OpenCode Go 账号测试 DeepSeek v4.1 Flash，默认使用临时演示数据")
    parser.add_argument("--data-root", type=Path, help="保留项目、草稿与社区数据的本地目录")
    parser.add_argument("--game-root", type=Path,
                        help="将游戏安装与目录选择保存在指定的本机目录，独立于临时社区数据")
    parser.add_argument("--port", type=int, default=int(os.environ.get("ATLAS_PORT", "18184")))
    parser.add_argument("--mode", choices=("standalone", "cloud", "local"),
                        default=os.getenv("ATLAS_MODE", "standalone"))
    parser.add_argument("--cloud-url", default=os.getenv("ATLAS_CLOUD_URL"), help="本地客户端所连接的社区地址")
    args = parser.parse_args()
    if args.mode == "local":
        from atlas.gateway.local import community_origin
        if args.opencode_go:
            parser.error("模型配置属于社区服务，请在 cloud 或 standalone 使用 --opencode-go")
        try:
            origin = community_origin(args.cloud_url)
        except ValueError as exc:
            parser.error(str(exc))
        if origin in {f"http://127.0.0.1:{args.port}", f"http://localhost:{args.port}"}:
            parser.error("本地服务与社区服务不能使用同一个监听地址")
        os.environ["ATLAS_CLOUD_URL"] = origin
    os.environ["ATLAS_MODE"] = args.mode
    if args.data_root:
        os.environ["ATLAS_DATA"] = str(args.data_root.expanduser().resolve())
    if args.game_root:
        os.environ["ATLAS_MVP_ROOT"] = str(args.game_root.expanduser().resolve())
    if not args.opencode_go:
        storage = BASE / "data"
        os.environ.setdefault("ATLAS_DATA", str(storage if args.mode == "standalone" else storage / args.mode))
        os.environ.setdefault("ATLAS_MVP_ROOT", str(BASE / ".mc-dev"))
        uvicorn.run("atlas.server:app", host="127.0.0.1", port=args.port, log_level="info")
        return

    # Keep a paid provider opt-in scoped to localhost. A persistent workspace
    # stores projects, never the credential returned by the CLI.
    with tempfile.TemporaryDirectory(prefix="atlas-demo-") as folder:
        if not args.data_root:
            os.environ["ATLAS_DATA"] = str(Path(folder) / "data")
        if not args.game_root:
            os.environ["ATLAS_MVP_ROOT"] = str(Path(folder) / "game")
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        from atlas.ai import settings as ai_settings
        from scripts.seed import app, seed
        try:
            use_opencode_go()
        except RuntimeError as exc:
            parser.error(str(exc))
        try:
            seed()
            app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
            print(f"本机演示 http://127.0.0.1:{args.port}/  ·  DeepSeek v4.1 Flash")
            uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
        finally:
            ai_settings.development_defaults.clear()


if __name__ == "__main__":
    main()
