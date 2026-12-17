"""Optional read-only index layout, shared by text and vector adapters."""

import os
from pathlib import Path

ROOT = Path(os.getenv("ATLAS_WIKI_DIR") or Path(__file__).resolve().parents[3] / "BlockAtlas-Wiki").resolve()
JAVA = ROOT / "java-1.20.1.sqlite3"
LEXICAL = ROOT / "keywords-1.20.1.sqlite3"
RECIPES = ROOT / "recipes-1.20.1.sqlite3"
FILES = (JAVA, LEXICAL, RECIPES, ROOT / "model/tokenizer.json", ROOT / "model/model_fp16.onnx")
