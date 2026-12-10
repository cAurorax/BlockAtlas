---
version: "2.0"
name: BlockAtlas-Spatial-Voxel-Craft
description: >
  A spatial floating-HUD design system blending modern developer-tool precision (frosted obsidian
  surfaces, 1px specular hairline borders, glowing custom XP sliders, Bento cockpits) with living
  Minecraft 3D geometry (grid-aligned 14-block Floating Sky-Island, reactive Beacon Pedestal,
  Minecraft Hotbar top navigation with 1-6 hotkeys, and animated living ambient backdrop).
  Supports both Obsidian Night (dark default) and Overworld Workshop (light) modes completely offline.

colors:
  dark:
    canvas: "#080c0a"
    surface-1: "#0e1512"
    surface-2: "#141d19"
    surface-3: "#1b2722"
    surface-elevated: "rgba(18, 28, 23, 0.84)"
    ink: "#eef5f0"
    ink-soft: "#c0d1c5"
    muted: "#7e9587"
    hairline: "rgba(255, 255, 255, 0.08)"
    hairline-strong: "rgba(62, 207, 142, 0.24)"
  light:
    canvas: "#f1f5ef"
    surface-1: "#ffffff"
    surface-2: "#f5f8f2"
    surface-3: "#e8efe4"
    surface-elevated: "rgba(255, 255, 255, 0.90)"
    ink: "#162920"
    ink-soft: "#334b3e"
    muted: "#5b6e62"
    hairline: "#d7e1d4"
    hairline-strong: "#9bc4ad"
  primary:
    emerald: "#3ecf8e"
    emerald-deep: "#1e9e68"
    emerald-glow: "rgba(62, 207, 142, 0.28)"
  ores:
    diamond: "#38bdf8"
    gold-xp: "#facc15"
    amethyst: "#a78bfa"
    redstone: "#f87171"
    lapis: "#60a5fa"

typography:
  sans: '"PingFang SC", "Microsoft YaHei", "Inter", system-ui, sans-serif'
  mono: '"JetBrains Mono", "Cascadia Code", Consolas, ui-monospace, monospace'
  scale:
    hero: "clamp(30px, 3.2vw, 46px) / 720 / -0.02em"
    h1: "28px / 700 / -0.015em"
    h2: "18px / 650 / -0.01em"
    body: "14px / 400 / 1.65"
    caption: "12px / 500"
    micro: "10.5px / 700 / +0.08em (uppercase monospace tags)"

radii:
  card: "16px"
  panel: "14px"
  control: "10px"
  pill: "999px"
  pixel-block: "6px"

motion:
  card-tilt: "transform 0.14s cubic-bezier(0.2, 0.8, 0.2, 1)"
  hover-lift: "0.18s ease"
  voxel-orbit: "requestAnimationFrame damped inertia"
---

# BlockAtlas Design System — Obsidian & Emerald Voxel Craft

## 1. Visual Thesis
BlockAtlas is a local-first Minecraft Java 1.20.1 / Fabric player community, modpack workbench, AI toolset, and launcher. Its UI pairs **quiet developer-tool restraint** (inspired by Linear, Raycast, and Supabase in `voltagent/awesome-design-md`) with **tactile Minecraft 3D geometry**:
- **Dark-first Obsidian Canvas (`data-theme="dark"`)** makes gameplay screenshots, glowing emerald accents, and 3D pixel blocks pop cleanly while staying readable for long sessions.
- **Overworld Light Mode (`data-theme="light"`)** remains a first-class toggleable option with crisp alabaster/stone surfaces and deep pine ink.
- **100% Offline Craft**: All 3D Minecraft block textures, cube geometry, specular tilt cards, and XP pixel particles are rendered locally with Canvas 2D + CSS 3D `preserve-3d` (zero external CDN requests).

## 2. Surface Ladder & Borders
Never stack identical surface hexes on top of each other. Every container steps cleanly:
1. **Canvas (`--bg`)**: Page backdrop with faint emerald/diamond ambient radial bloom.
2. **Surface 1 (`--paper` / `--surface-1`)**: Primary panels, community cards, mod cards, launch cards.
3. **Surface 2 (`--surface-2`)**: Nested sub-panels, chat feeds, preset bars, secondary toolbars.
4. **Surface 3 (`--surface-3`)**: Chips, pill controls, table headers, hover states.
- Borders use `1px solid var(--line)` with an optional top highlight (`inset 0 1px 0 rgba(255,255,255,0.06)`) to establish physical depth without noisy drop shadows.

## 3. Minecraft Ore Color Semantics
Reserve saturated colors strictly for meaning:
- **Emerald (`--green-bright: #3ecf8e`)**: Primary CTAs, active navigation, healthy status, confirmed sync.
- **Diamond (`#38bdf8`)**: Cloud Modrinth discovery, telemetry links, resource discovery.
- **Amethyst (`#a78bfa`)**: AI Workshop & multimodal vision search.
- **Gold / XP (`#facc15`)**: Bookmarks/favorites, S-grade health core, highlight badges.
- **Redstone (`#f87171`)**: Conflicts, missing dependencies, destructive actions.

## 4. Spatial Architecture, Motion & 3D Elements (`atlas/web/js/voxel-3d.js`)
- **Floating Top Glass HUD + Minecraft Hotbar Navigation**: Replaces traditional left sidebars with a centered `62px` translucent command bar (`#app > .sidebar`) containing the 3D Grass Block emblem, horizontal `1–6` Hotbar slots with keyboard shortcuts, Theme Switcher, inline Notification Bell, and Player Portrait dropdown.
- **Living Ambient World Canvas (`mountLivingBackdrop`)**: Fixed full-viewport backdrop behind `#app` rendering volumetric drifting light orbs, a subtle receding perspective horizon grid, and parallax pixel fireflies.
- **Grid-Aligned Multi-Block 3D Dioramas**:
  - **14-Block Floating Sky-Island (`skyisland` in Login & `玩家广场` Hero)**: 3×3 Grass/Dirt/Stone/Diamond crust + 3D Oak Tree + Crafting Table + interactive clickable Redstone Lamp (click toggles lit/unlit texture & glow).
  - **Reactive 3D Beacon Pedestal (`launcher` in `启动游戏`)**: Obsidian-Emerald base + glowing Beacon core + orbiting diamond/emerald/amethyst crystal shards whose beam height and spin speed react live to launcher status.
  - **Workbench Core (`整合包健康度`)**: Floating interactive 3D core cube whose pedestal aura reflects the pack grade (`S`/`A`/`B`/`C`).
- **Custom Sliders, Switches & Editorial Bento**:
  - **Launch Cockpit (`atlas/web/js/launch.js`)**: Visual RAM `.mc-slider` with dynamic `--pct` emerald-diamond XP fill, live monitor aspect preview, `.mc-switch` tactile toggle, and 3-tab Studio Drawer.
  - **Editorial Featured Bento (`玩家广场`)**: First post with media spans full width as a horizontal magazine showcase on desktop.
- **3D Specular Tilt Cards**: Cards (`.resource`, `.ai-tool`, `.journal-card`) respond subtly to pointer movement (`--rx`, `--ry`, cursor specular glare) on fine pointers, strictly respecting `prefers-reduced-motion: reduce`.

## 5. Accessibility & Compatibility Guarantees
- All animated 3D rotations, particles, and card tilts automatically stop or flatten under `@media (prefers-reduced-motion: reduce)`.
- Interactive 3D overlays never intercept clicks on form controls, links, or existing community selectors.
- Every UI view works across desktop (`> 1100px`), tablet (`<= 900px`), and narrow mobile (`<= 720px`) without horizontal overflow.
