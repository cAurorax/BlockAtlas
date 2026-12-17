"""Fetch the pinned game, Java and Fabric from their manifests.

The launcher library's installer uses a global HTTP transport, resets progress
per stage and cannot pause its worker pool. Keep its rule and command handling,
but own this task's network sessions, verified files and cancellation points.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from pathlib import Path

from .. import mods_sync, spec
from .asset_index import prepare_asset_index
from .files import destination, publish_metadata
from .manifest import plan
from .sources import Sources


def download_runtime(root, task):
    """Return a finalizer so the last profile and task completion are atomic."""
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError("游戏目录不能是链接，请重新选择安装目录")
    root = root.resolve()
    with ExitStack() as stack:
        source = Sources(task, stack)
        install = plan(source, spec._mcl())
        files, index = install.files, install.asset_index
        publish_index = prepare_asset_index(root, install.game, index)
        task.advance(
            len(index),
            total=len(index) + sum(item.size for item in files),
            stage="下载与校验",
            detail="正在检查已下载的文件",
        )
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="atlas-file") as pool:
            jobs = {pool.submit(source.fetch, root, file): file for file in files}
            try:
                for done in as_completed(jobs):
                    size = done.result()
                    file = jobs[done]
                    # Two Fabric Maven dependencies advertise only a checksum.
                    # Include their verified size in both numerator and denominator.
                    task.advance(
                        size, total=None if file.size else task.total + size, detail=Path(file.path).name
                    )
            finally:
                for job in jobs:
                    job.cancel()

    task.checkpoint()
    mods_sync.ensure_fabric_api(install=task)

    def publish():
        # Do not point an existing game at new objects until every download
        # has succeeded and the task has passed its final cancellation check.
        publish_index()
        # The Fabric profile is written last, so cancelling a download does not
        # leave a launchable but incomplete version behind.
        for data in (install.game, install.fabric):
            profile = destination(root, f"versions/{data['id']}/{data['id']}.json")
            publish_metadata(profile, data)

    return publish
