"""Run with `python -m atlas.tools.verify_modpreview`.

Static checks for the Mod 3D preview page: route wiring, card entry points,
scene coverage, and the draggable/animation styles that make a preview useful.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "atlas" / "web"

js = (WEB / "js" / "mod-preview.js").read_text(encoding="utf-8")
css = (WEB / "css" / "mod-preview.css").read_text(encoding="utf-8")
app = (WEB / "js" / "app.js").read_text(encoding="utf-8")
html = (WEB / "index.html").read_text(encoding="utf-8")

assert "export async function modPreviewView" in js
assert "from './voxel-3d.js'" in js and "createCubeEl" in js
for scene in ("tree", "recipe", "hunger", "performance", "shader", "map", "foundation", "core"):
    assert f"  {scene}: {{" in js, scene
assert "pointerdown" in js and "pointermove" in js and "pointerup" in js
assert "data-vx-action=\"demo\"" in js

for marker in (".mp-stage", ".mp-island", "@keyframes mp-tree-fall", ".mp-shader-on", ".mp-hunger"):
    assert marker in css, marker

assert "import {modPreviewView} from './mod-preview.js'" in app
assert "mod:()=>modPreviewView" in app
assert "data-preview=" in app and "bindPreview(" in app
assert "/static/css/mod-preview.css" in html

print("PASS: Mod 3D preview route, card entry, scenes, drag demo and styles are wired.")
