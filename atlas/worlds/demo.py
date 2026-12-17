"""Bundled sample worlds and gallery art."""

import math
import os
import random
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

from atlas.core.paths import FRONTEND

from .files import directory, is_link
from .nbt import NbtWriter


def create_demo(saves, gallery):
    for index, (slug, name, seed) in enumerate(
        (
            ("atlas-pine-bay", "松林入海口", -7309214051862137841),
            ("atlas-sunset-mesa", "赤砂观测站", 6521948306486324173),
        )
    ):
        scene = demo_scene(index)
        path = saves / slug
        suffix = 1
        marker = ".blockatlas-demo"
        while os.path.lexists(path):
            if (
                not is_link(path)
                and path.is_dir()
                and not is_link(path / marker)
                and (path / marker).is_file()
            ):
                break
            suffix += 1
            path = saves / f"{slug}-{suffix}"
        if not os.path.lexists(path):
            with tempfile.TemporaryDirectory(dir=saves, prefix=".demo-") as tmp:
                world = directory(Path(tmp) / slug)
                data = {
                    "LevelName": (8, name),
                    "DataVersion": (3, 3465),
                    "version": (3, 19133),
                    "GameType": (3, index),
                    "Difficulty": (1, 3 if index == 0 else 1),
                    "hardcore": (1, 0),
                    "allowCommands": (1, index),
                    "Time": (4, 347200 + 89000 * index),
                    "LastPlayed": (4, int(time.time() * 1000) - index * 3600000),
                    "WorldGenSettings": (10, demo_generator(seed)),
                    "Version": (
                        10,
                        {"Name": (8, "1.20.1"), "Id": (3, 3465), "Series": (8, "main"), "Snapshot": (1, 0)},
                    ),
                }
                (world / "level.dat").write_bytes(NbtWriter().write({"Data": (10, data)}))
                (world / marker).touch()
                (directory(world / "region") / "r.0.0.mca").write_bytes(bytes(8192))
                side = min(scene.width, scene.height)
                left = (scene.width - side) // 2
                top = (scene.height - side) // 2
                resample = Image.Resampling.LANCZOS if side >= 256 else Image.Resampling.NEAREST
                scene.crop((left, top, left + side, top + side)).resize((64, 64), resample).save(
                    world / "icon.png"
                )
                world.rename(path)
        gallery.demo(slug, scene)


def demo_generator(seed):
    dimensions = {}
    for dim, settings, biome in (
        ("overworld", "overworld", "overworld"),
        ("the_nether", "nether", "nether"),
        ("the_end", "end", None),
    ):
        source = {"type": (8, "minecraft:the_end")}
        if biome:
            source = {"type": (8, "minecraft:multi_noise"), "preset": (8, "minecraft:" + biome)}
        generator = {
            "type": (8, "minecraft:noise"),
            "settings": (8, "minecraft:" + settings),
            "biome_source": (10, source),
        }
        dimensions["minecraft:" + dim] = (10, {"type": (8, "minecraft:" + dim), "generator": (10, generator)})
    return {
        "seed": (4, seed),
        "generate_features": (1, 1),
        "bonus_chest": (1, 0),
        "dimensions": (10, dimensions),
    }


DEMO_ASSETS = ("iris-sunset.png", "iris-mountain.png")


def demo_scene(index):
    """Load a bundled HD Minecraft screenshot cropped to 16:9, or paint a pixel fallback."""
    asset = (
        FRONTEND
        / "images"
        / "mod-preview"
        / DEMO_ASSETS[index % len(DEMO_ASSETS)]
    )
    if asset.is_file():
        try:
            with Image.open(asset) as raw:
                im = raw.convert("RGB")
                target = 16 / 9
                ratio = im.width / im.height
                if ratio > target:
                    w = round(im.height * target)
                    x = (im.width - w) // 2
                    im = im.crop((x, 0, x + w, im.height))
                elif ratio < target:
                    h = round(im.width / target)
                    y = (im.height - h) // 2
                    im = im.crop((0, y, im.width, y + h))
                return im.resize((1280, 720), Image.Resampling.LANCZOS)
        except OSError:
            pass
    rng = random.Random(417 + index)
    im = Image.new("RGB", (320, 180))
    draw = ImageDraw.Draw(im)
    zenith, horizon = ((79, 155, 202), (214, 236, 219)) if not index else ((95, 96, 162), (255, 186, 123))
    for y in range(180):
        t = min(1, y / 110)
        draw.line((0, y, 319, y), fill=tuple(round(a + (b - a) * t) for a, b in zip(zenith, horizon)))
    sun = 248 if not index else 68
    draw.rectangle((sun, 31, sun + 16, 47), fill="#fff2bc")
    for x, y in [(20, 34), (112, 18), (214, 49)]:
        draw.rectangle((x, y, x + 36, y + 4), fill="#eff0de")
        draw.rectangle((x + 9, y - 3, x + 23, y), fill="#eff0de")
    for depth, color in enumerate(("#91adb0", "#648d96") if not index else ("#bf9394", "#b17160")):
        for x in range(0, 320, 4):
            y = 82 + depth * 12 + int(9 * math.sin(x / 29 + index + depth * 3) + 5 * math.cos(x / 13))
            draw.rectangle((x, y // 3 * 3, x + 3, 179), fill=color)
    draw.rectangle((0, 105, 319, 179), fill="#518e9f" if not index else "#ac8582")
    for _ in range(180):
        x, y = rng.randrange(320), rng.randrange(107, 180)
        draw.line((x, y, x + rng.randrange(2, 12), y), fill="#81b1b6" if not index else "#dec09f")
    for row in range(25):
        for col in range(-22, 24):
            x = 155 + col * 12
            base = 103 + row * 4
            shore = 90 + 37 * math.sin(row / 4)
            if shore < x < 315 - row * 3:
                continue
            height = int(max(0, (shore - x) / 38) + 2 * math.sin(col / 4 + row / 5))
            y = base - height * 4
            green = (
                rng.choice(("#83aa59", "#779f50", "#91b263"))
                if not index
                else rng.choice(("#dd9256", "#e8aa68", "#d18750"))
            )
            draw.polygon([(x - 7, y), (x, y - 3), (x + 7, y), (x, y + 3)], fill=green)
            draw.polygon(
                [(x - 7, y), (x, y + 3), (x, y + 7), (x - 7, y + 4)],
                fill="#64764c" if not index else "#ab6346",
            )
            draw.polygon(
                [(x, y + 3), (x + 7, y), (x + 7, y + 4), (x, y + 7)],
                fill="#475e40" if not index else "#8c5245",
            )
            if rng.random() < 0.045 and 0 < x < shore - 10:
                draw.rectangle((x - 1, y - 13, x + 1, y - 1), fill="#674f39")
                if not index:
                    for rise, width in ((10, 6), (15, 4), (20, 2)):
                        draw.rectangle((x - width, y - rise, x + width, y - rise + 6), fill="#345e49")
                        draw.rectangle((x - width, y - rise, x, y - rise + 4), fill="#4c7953")
                else:
                    draw.rectangle((x - 2, y - 15, x + 1, y), fill="#547446")
                    draw.rectangle((x + 2, y - 10, x + 4, y - 7), fill="#65814b")
    return im
