"""Run with `python -m tests.integration.resources.verify_modpreview`.

Static checks for the Mod 3D preview page: route wiring, card entry points,
scene coverage, and the draggable/animation styles that make a preview useful.
"""

from tests.support.paths import ROOT

WEB = ROOT / "frontend"

js = (WEB / "js" / "resources" / "mod-preview.js").read_text(encoding="utf-8")
css = (WEB / "css" / "resources" / "mod-preview.css").read_text(encoding="utf-8")
app = (WEB / "js" / "app.js").read_text(encoding="utf-8")
html = (WEB / "index.html").read_text(encoding="utf-8")

assert "export async function modPreviewView" in js
assert "from '../shared/voxel-3d.js'" in js and "createCubeEl" in js
for scene in ("tree", "recipe", "hunger", "performance", "shader", "map", "foundation", "core"):
    assert f"  {scene}: {{" in js, scene
assert "pointerdown" in js and "pointermove" in js and "pointerup" in js
assert "data-vx-action=\"demo\"" in js

for marker in (".mp-stage", ".mp-island", "@keyframes mp-tree-fall", ".mp-shader-on", ".mp-hunger", ".mp-media-mode", ".mp-shot"):
    assert marker in css, marker

assert "scene.media" in js and "mp-media" in js
for asset in (
    "fallingtree-demo.gif",
    "appleskin-hunger.png",
    "appleskin-saturation.png",
    "appleskin-health.png",
    "xaeros-minimap.png",
    "jei-recipe-gui.png",
    "jei-header.jpeg",
    "sodium-comparison.png",
    "sodium-underwater.webp",
    "sodium-biome.webp",
    "sodium-fluid.webp",
    "sodium-shading.webp",
    "iris-sunset.png",
    "iris-mountain.png",
    "iris-crying-obsidian.png",
    "iris-grand-teton.png",
    "fabric-api-icon.png",
):
    assert (WEB / "images" / "mod-preview" / asset).exists(), asset

routes = "".join(app.split())
assert "import{modPreviewView}from'./resources/mod-preview.js'" in routes
assert "mod:()=>modPreviewView(" in routes
assert "renderLibraryView(" in app and "'./resources/library-view.js'" in app
library = (WEB / "js" / "resources" / "library-view.js").read_text(encoding="utf-8")
cards = (WEB / "js" / "resources" / "library-items.js").read_text(encoding="utf-8")
assert "modCard(" in library and "bindPreview(" in library
assert "data-preview=" in cards and 'class="resource-open"' in cards
assert "/static/css/resources/mod-preview.css" in html

print("PASS: Mod 3D preview route, card entry, scenes, drag demo and styles are wired.")
