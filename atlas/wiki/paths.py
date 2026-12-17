"""Optional read-only index layout, shared by text and vector adapters."""

import os
from pathlib import Path

BUNDLED = Path(__file__).resolve().parents[2] / "wiki-assets"
# Keep explicit overrides isolated, including empty test and deployment directories.
_default = BUNDLED if BUNDLED.is_dir() else BUNDLED.parents[1] / "BlockAtlas-Wiki"
ROOT = Path(os.getenv("ATLAS_WIKI_DIR") or _default).resolve()
JAVA = ROOT / "java-1.20.1.sqlite3"
LEXICAL = ROOT / "keywords-1.20.1.sqlite3"
RECIPES = ROOT / "recipes-1.20.1.sqlite3"
FILES = (JAVA, LEXICAL, RECIPES, ROOT / "model/tokenizer.json", ROOT / "model/model_fp16.onnx")
