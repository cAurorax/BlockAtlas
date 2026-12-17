"""Filesystem locations shared by the application, scripts and bundled desktop service.

Resolve read-only assets relative to the module, never to the caller's working
directory. Runtime storage may be redirected through ATLAS_DATA at the entry point.
"""

from pathlib import Path

ATLAS_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ATLAS_ROOT.parent
FRONTEND = PROJECT_ROOT / "frontend"
DEMO = PROJECT_ROOT / "mc-demo"
DEFAULT_DATA = ATLAS_ROOT / "data"
