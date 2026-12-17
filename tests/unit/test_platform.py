"""Exercise platform boundaries without running Java or a native picker."""

import io
import os
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import HTTPException

from atlas.launch import _picker, dialogs, java


def test_java_probe_reads_stderr(monkeypatch, tmp_path):
    executable = tmp_path / "Java Home" / "java.exe"
    run = Mock(
        return_value=SimpleNamespace(
            stderr=(
                b"noise: \xff\r\n  java.vendor = Example JVM  \r\n"
                b"  java.vendor.url = ignored\n  java.version = 23-ea+2\n  os.arch = amd64\n"
            )
        )
    )
    monkeypatch.setattr(java.subprocess, "run", run)
    info = java._java_release(executable)
    assert info == {"vendor": "Example JVM", "version": "23-ea+2", "arch": "amd64"}
    assert java._major(info["version"]) == 23
    run.assert_called_once_with(
        [str(executable), "-XshowSettings:properties", "-version"],
        capture_output=True,
        timeout=java.spec.JAVA_RELEASE_TIMEOUT,
    )


@pytest.mark.parametrize("error", [PermissionError(), subprocess.TimeoutExpired("java", 1)])
def test_unavailable_java_has_unknown_release(monkeypatch, tmp_path, error):
    monkeypatch.setattr(java.subprocess, "run", Mock(side_effect=error))
    info = java._java_release(tmp_path / "java.exe")
    assert info == {"vendor": "", "version": "", "arch": ""}
    assert java._major(info["version"]) == 0


def executable_at(root, name="java.exe"):
    path = root / "bin" / name
    path.parent.mkdir(parents=True)
    path.touch()
    return path.resolve()


@pytest.fixture
def game(tmp_path, monkeypatch):
    root = tmp_path / ".minecraft"
    monkeypatch.setattr(java.spec, "minecraft_dir", lambda: root)
    return root


def test_candidate_order_duplicates_and_limit(game, tmp_path, monkeypatch):
    runtime = executable_at(game / "runtime/gamma/windows-x64/gamma")
    on_path = executable_at(tmp_path / "path")
    home = executable_at(tmp_path / "home", "java")
    vendor = tmp_path / "vendor"
    jre = executable_at(vendor / "jdk/jre")
    nested = executable_at(vendor / "other/release")
    monkeypatch.setattr(java.shutil, "which", lambda name: str(on_path))
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(java.spec, "JAVA_SEARCH_ROOTS", [tmp_path / "missing", vendor])
    monkeypatch.setattr(java.spec, "JAVA_SCAN_LIMIT", 10)
    assert java._candidate_paths() == [runtime, on_path, home, jre, nested]
    monkeypatch.setattr(java.spec, "JAVA_SCAN_LIMIT", 2)
    assert java._candidate_paths() == [runtime, on_path]


def test_java_selection_falls_back_as_installs_disappear(game, tmp_path, monkeypatch):
    rows = []
    for version, source in [(25, "system"), (21, "system"), (17, "mojang"), (8, "system")]:
        path = executable_at(tmp_path / str(version))
        rows.append(dict(path=str(path), major=version, source=source))
    monkeypatch.setattr(java, "java_catalog", lambda connection: rows)
    bundled = executable_at(
        game / "runtime/java-runtime-gamma/windows-x64/java-runtime-gamma",
        "java.exe" if os.name == "nt" else "java",
    )
    preferred = rows[1]["path"]
    assert java.resolve_java(None, preferred) == preferred
    assert java.resolve_java(None) == str(bundled)
    bundled.unlink()
    for index in [2, 1, 0, 3]:
        expected = rows[index]["path"]
        assert java.resolve_java(None, str(bundled)) == expected
        (tmp_path / str(rows[index]["major"]) / "bin/java.exe").unlink()
    assert java.resolve_java(None) == ""


@pytest.fixture
def picker(monkeypatch):
    # Replace both OS boundaries before any picker code runs, including on Linux.
    monkeypatch.setattr(dialogs, "os", SimpleNamespace(name="nt"))
    process = MagicMock()
    process.TimeoutExpired = subprocess.TimeoutExpired
    monkeypatch.setattr(dialogs, "subprocess", process)
    monkeypatch.setattr(dialogs, "_dialog_visible", Mock(return_value=False))
    child = process.Popen.return_value.__enter__.return_value
    child.returncode = 0
    child.poll.return_value = 0
    return child


@pytest.mark.parametrize(
    "mode,choose,args,result",
    [
        ("open", dialogs.choose_open_path, (), "日志 文件.log"),
        ("save", dialogs.choose_save_path, ("默认.log",), "新日志.log"),
        ("directory", dialogs.choose_install_directory, (), ""),
    ],
)
def test_picker_result(picker, tmp_path, mode, choose, args, result):
    picker.communicate.return_value = (result.encode(), None)
    assert choose(tmp_path, *args) == result
    assert dialogs.subprocess.Popen.call_args.args[0][-3:] == [mode, str(tmp_path), args[0] if args else ""]
    picker.kill.assert_not_called()


@pytest.mark.parametrize("spawn_failed", [True, False])
def test_picker_unavailable(picker, tmp_path, spawn_failed):
    if spawn_failed:
        dialogs.subprocess.Popen.side_effect = OSError()
    else:
        picker.returncode = 1
        picker.communicate.return_value = (b"ignored", None)
    with pytest.raises(HTTPException) as error:
        dialogs.choose_open_path(tmp_path)
    assert error.value.status_code == 503


@pytest.mark.parametrize("visible,elapsed,status", [(False, 8, 503), (True, 600, 408)])
def test_picker_timeout_reaps_child(picker, tmp_path, monkeypatch, visible, elapsed, status):
    monkeypatch.setattr(dialogs, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, elapsed])))
    dialogs._dialog_visible.return_value = visible
    picker.poll.return_value = None
    picker.communicate.side_effect = [subprocess.TimeoutExpired("picker", 0.08), (b"", None)]
    with pytest.raises(HTTPException) as error:
        dialogs.choose_install_directory(tmp_path)
    assert error.value.status_code == status
    picker.kill.assert_called_once_with()
    picker.communicate.assert_called_with()


def test_picker_abort_reaps_child(picker, tmp_path):
    abort = threading.Event()
    abort.set()
    picker.poll.return_value = None
    assert dialogs.choose_save_path(tmp_path, "log.txt", abort=abort) == ""
    picker.kill.assert_called_once_with()
    picker.communicate.assert_called_once_with()


@pytest.mark.parametrize(
    "mode,method,selected",
    [
        ("directory", "askdirectory", "游戏 目录"),
        ("save", "asksaveasfilename", "启动记录.log"),
        ("open", "askopenfilename", ""),
    ],
)
def test_dialog_host_uses_nearest_existing_directory(monkeypatch, tmp_path, mode, method, selected):
    # Exercise the actual child-side protocol without creating a window or loading Tcl.
    owner = Mock()
    choose = Mock(return_value=str(tmp_path / selected) if selected else "")
    tk = SimpleNamespace(Tk=lambda: owner, filedialog=SimpleNamespace(**{method: choose}))
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setattr(_picker, "ctypes", MagicMock())
    output = io.BytesIO()
    monkeypatch.setattr(_picker, "sys", SimpleNamespace(stdout=SimpleNamespace(buffer=output)))

    _picker.main(mode, str(tmp_path / "missing" / "logs"), "默认.log")

    options = choose.call_args.kwargs
    assert options["parent"] is owner
    assert options["initialdir"] == str(tmp_path)
    if mode == "directory":
        assert options["mustexist"]
    if mode == "save":
        assert options["initialfile"] == "默认.log"
        assert options["defaultextension"] == ".log"
    assert output.getvalue().decode("utf-8") == choose.return_value
    owner.destroy.assert_called_once_with()


@pytest.mark.parametrize("suffix", ["", "runtime/.."])
def test_java_source_requires_a_directory_boundary(game, tmp_path, monkeypatch, suffix):
    bundled = executable_at(game / "runtime/gamma")
    sibling = executable_at(tmp_path / ".minecraft-backup")
    root = game.with_name(".MINECRAFT") if os.name == "nt" else game
    monkeypatch.setattr(java.spec, "minecraft_dir", lambda: root / suffix)
    monkeypatch.setattr(java, "_candidate_paths", lambda: [sibling, bundled])
    monkeypatch.setattr(java, "_java_release", lambda path: {"version": "17", "arch": "", "vendor": ""})
    assert {row["path"]: row["source"] for row in java.scan_java()} == {
        str(bundled): "mojang",
        str(sibling): "system",
    }
