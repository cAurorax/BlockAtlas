"""Drive the real download controller and preferences with simulated file transfers."""
from pathlib import Path
from time import sleep
from unittest.mock import patch

from tests.support.browser import run_browser
from tests.support.installed import fake_runtime


def run():
    from atlas.launch import dialogs, downloads, spec

    def choose(_initial, *, abort):
        return str(spec.default_root() / "测试下载目录")

    count = 0

    def download(root: Path, task):
        nonlocal count
        count += 1
        assert root.parent == spec.default_root() / "测试下载目录"
        mb = 1024 * 1024
        task.advance(total=100 * mb, stage="下载与校验", detail="读取清单")
        if count == 3:
            raise ValueError("模拟资源下载失败")
        if count == 4:
            task.advance(100 * mb, detail="资源索引已核验")
            return lambda: None
        # Keep the first transfer alive until the UI explicitly cancels it,
        # including on machines where the browser navigates slowly.
        if count == 1:
            task.advance(30 * mb, detail="测试文件")
            for _ in range(150):
                sleep(.1)
                task.checkpoint()
            raise TimeoutError("No cancellation received")
        for _ in range(20):
            sleep(.18)
            task.advance(5 * mb, detail="测试文件")
        return fake_runtime

    with patch.object(dialogs, "choose_install_directory", choose), patch.object(downloads, "download_runtime", download):
        run_browser("launch/install.cjs")


if __name__ == "__main__":
    run()
