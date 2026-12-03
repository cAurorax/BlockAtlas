"""Compatibility shim: the implementation moved into ``atlas.launch``.

Importing ``atlas.log_analysis`` keeps working for callers (the TUI and the
verification scripts) while the module lives next to the rest of the launch
feature.
"""
from __future__ import annotations

from .launch.log_analysis import *  # noqa: F401,F403
from .launch.log_analysis import (  # noqa: F401
    ANSI_RE,
    HEADER_KEYS,
    HEADER_NOTIME_RE,
    HEADER_RE,
    LEVELS,
    SEVERITIES,
    Block,
    ParsedLog,
)
