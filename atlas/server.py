"""Uvicorn entrypoint. Use atlas.application.create_application for isolated apps."""

import os

from atlas.application import BASE, ROOT, Action, Import, QuickAdd, create_application, fail, install
from atlas.core.paths import DEFAULT_DATA

__all__ = ["BASE", "ROOT", "Action", "Import", "QuickAdd", "app", "create_application", "fail", "install"]

mode = os.getenv("ATLAS_MODE", "standalone")
app = create_application(
    os.environ.get("ATLAS_DATA", DEFAULT_DATA if mode == "standalone" else DEFAULT_DATA / mode),
    mode=mode,
    cloud_url=os.getenv("ATLAS_CLOUD_URL"),
)
