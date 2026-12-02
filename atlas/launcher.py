"""Compatibility facade for the 启动游戏 feature.

The implementation lives in :mod:`atlas.launch`; this module keeps the
historical import path (``atlas.launcher``) working for callers and tests.

Note for tests: only *objects* (modules, classes, the ``INSTALL`` / ``GAMES``
singletons) are shared by identity across this facade. Functions that a
sibling module calls through its own module reference cannot be redirected by
patching an attribute here — patch ``atlas.launch.spec`` / ``atlas.launch.dialogs``
for those.
"""
from __future__ import annotations

import subprocess  # noqa: F401 - kept so tests can patch launcher.subprocess

from . import ai_settings  # noqa: F401 - shared module object
from .launch import *  # noqa: F401,F403
from .launch import (  # noqa: F401
    dialogs,
    java,
    logs,
    memory,
    process,
    routes,
    runtime,
    settings,
    spec,
)
from .launch.java import (  # noqa: F401
    _candidate_paths,
    _java_release,
    _major,
)
from .launch.spec import _mcl  # noqa: F401
