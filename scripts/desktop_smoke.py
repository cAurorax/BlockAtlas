"""Opt-in Windows x64 player build and hidden WebView2 rendering check.

Use a trusted, unpacked Microsoft.Web.WebView2 SDK. No SDK installation, model
credentials, real game directory, existing browser profile or fixed port needed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree.ElementTree import parse

from tests.support.isolation import test_environment
from tests.support.server import serve

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"


def build(sdk: Path, compiler: Path, output: Path, flags: dict) -> Path:
    metadata = parse(sdk / "Microsoft.Web.WebView2.nuspec")
    version = metadata.findtext("./{*}metadata/{*}version")
    expected = (DESKTOP / "sdk-version.txt").read_text("utf-8-sig").strip()
    if version != expected:
        raise ValueError(f"需要 Microsoft.Web.WebView2 {expected}，当前为 {version}")
    output.mkdir()
    libraries = [
        sdk / "lib/net462/Microsoft.Web.WebView2.Core.dll",
        sdk / "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    ]
    for library in [*libraries, sdk / "runtimes/win-x64/native/WebView2Loader.dll"]:
        shutil.copyfile(library, output / library.name)
    player = output / "Player.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/codepage:65001",
            "/reference:System.Drawing.dll",
            "/reference:System.Windows.Forms.dll",
            *(f"/reference:{lib.name}" for lib in libraries),
            f"/out:{player.name}",
            str(DESKTOP / "Player.cs"),
        ],
        cwd=output,
        timeout=60,
        check=True,
        **flags,
    )
    return player


def check(root: Path, sdk: Path, compiler: Path) -> str:
    from atlas.application import create_application

    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    flags = {"startupinfo": startup, "creationflags": subprocess.CREATE_NO_WINDOW}
    player = build(sdk, compiler, root / "bin", flags)
    app = create_application(root / "community")
    with serve(app) as origin:
        # An explicit port also forbids fallback to an existing desktop service.
        env = dict(os.environ, ATLAS_DESKTOP_SMOKE_PORT=str(urlsplit(origin).port))
        result = subprocess.run(
            [str(player), "--smoke-test"], cwd=player.parent, timeout=60, env=env, check=False, **flags
        )
    proof = root / "evidence/desktop-smoke.txt"
    message = proof.read_text("utf-8-sig").strip() if proof.exists() else "没有生成渲染结果"
    if result.returncode or not message.startswith("PASS:"):
        raise RuntimeError(f"播放器退出码 {result.returncode}，{message}")
    return message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True, help="解压后的 WebView2 NuGet 包根目录")
    parser.add_argument("--compiler", type=Path, help="64 位 .NET Framework csc.exe")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("需要安装 WebView2 Runtime 的 64 位 Windows")
    compiler = args.compiler or Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not compiler.is_file() or not (args.sdk / "Microsoft.Web.WebView2.nuspec").is_file():
        parser.error("请检查编译器与 SDK 目录")
    results = ROOT / "test-results"
    results.mkdir(exist_ok=True)
    workspace = tempfile.TemporaryDirectory(prefix="desktop-", dir=results)
    try:
        root = Path(workspace.name)
        with patch.dict(os.environ, test_environment(str(root)), clear=True):
            proof = check(root, args.sdk.resolve(), compiler.resolve())
    finally:
        # WebView2 may release the temporary profile shortly after the form exits.
        deadline = monotonic() + 8
        while True:
            try:
                workspace.cleanup()
                break
            except OSError as exc:
                # The browser process may still hold a file or briefly add new
                # cache entries while it shuts down ("directory not empty").
                if getattr(exc, "winerror", None) not in {5, 32, 145} or monotonic() >= deadline:
                    raise
                sleep(0.2)
    (results / "desktop-smoke.txt").write_text(proof + "\n", "utf-8")
    print(proof)


if __name__ == "__main__":
    main()
