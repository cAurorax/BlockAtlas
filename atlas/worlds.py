"""Local Java Edition world archives and the player's screenshot gallery."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import os
import random
import shutil
import stat
import struct
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from backend.security import now
from .launch import spec

NUMBERS = {1: "b", 2: "h", 3: "i", 4: "q", 5: "f", 6: "d"}
ARRAYS = {11: "i", 12: "q"}
NBT_LIMIT = 16 << 20
IMPORT_LIMIT = 200 << 20


class NbtReader:
    """Read a named compound from a bounded gzip or uncompressed NBT stream."""

    def __init__(self, data):
        self.stream = io.BytesIO(data)
        self.nodes = 0

    def take(self, n):
        data = self.stream.read(n)
        if len(data) != n:
            raise ValueError("Truncated NBT")
        return data

    def number(self, fmt):
        return struct.unpack(">" + fmt, self.take(struct.calcsize(">" + fmt)))[0]

    def string(self):
        raw = self.take(self.number("H")).replace(b"\xc0\x80", b"\0")
        # Java DataInput uses modified UTF-8, including UTF-16 surrogate pairs.
        value = raw.decode("utf-8", "surrogatepass")
        return value.encode("utf-16-be", "surrogatepass").decode("utf-16-be", "replace")

    def payload(self, tag, depth=0):
        self.nodes += 1
        if depth > 128 or self.nodes > 500000:
            raise ValueError("NBT complexity limit")
        if tag in NUMBERS:
            return self.number(NUMBERS[tag])
        if tag == 8:
            return self.string()
        if tag == 10:
            result = {}
            while child := self.number("B"):
                name = self.string()
                result[name] = self.payload(child, depth + 1)
            return result
        if tag in (7, 9, 11, 12):
            child = self.number("B") if tag == 9 else None
            count = self.number("i")
            if count < 0 or count > NBT_LIMIT:
                raise ValueError("Invalid NBT length")
            if tag == 7:
                return self.take(count)
            if tag == 9:
                if child > 12 or (child == 0 and count):
                    raise ValueError("Invalid NBT list")
                return [self.payload(child, depth + 1) for _ in range(count)]
            fmt = ARRAYS[tag]
            if count > 500000:
                raise ValueError("NBT array limit")
            return struct.unpack(f">{count}{fmt}", self.take(count * struct.calcsize(">" + fmt)))
        raise ValueError("Invalid NBT tag")

    def read(self):
        if self.stream.getvalue().startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=self.stream) as gz:
                data = gz.read(NBT_LIMIT + 1)
            if len(data) > NBT_LIMIT:
                raise ValueError("Oversized level.dat")
            self.stream = io.BytesIO(data)
        if self.number("B") != 10:
            raise ValueError("Expected root compound")
        self.string()
        return self.payload(10)


class NbtWriter:
    """Encode named (tag id, value) entries; lists carry their element tag."""

    def __init__(self):
        self.stream = io.BytesIO()

    def number(self, fmt, value):
        self.stream.write(struct.pack(">" + fmt, value))

    def string(self, text):
        units = text.encode("utf-16-be", "surrogatepass")
        raw = "".join(chr(u) for (u,) in struct.iter_unpack(">H", units))
        data = raw.encode("utf-8", "surrogatepass").replace(b"\0", b"\xc0\x80")
        self.number("H", len(data))
        self.stream.write(data)

    def payload(self, tag, value):
        if tag in NUMBERS:
            self.number(NUMBERS[tag], value)
        elif tag == 8:
            self.string(value)
        elif tag == 10:
            for name, (child, item) in value.items():
                self.number("B", child)
                self.string(name)
                self.payload(child, item)
            self.number("B", 0)
        elif tag == 9:
            child, items = value
            self.number("B", child)
            self.number("i", len(items))
            for item in items:
                self.payload(child, item)
        elif tag in (7, 11, 12):
            self.number("i", len(value))
            data = bytes(value) if tag == 7 else struct.pack(f">{len(value)}{ARRAYS[tag]}", *value)
            self.stream.write(data)
        else:
            raise ValueError("Invalid NBT tag")

    def write(self, compound, compressed=True):
        self.stream = io.BytesIO()
        self.number("B", 10)
        self.string("")
        self.payload(10, compound)
        data = self.stream.getvalue()
        return gzip.compress(data) if compressed else data


def valid_name(name):
    return (bool(name) and name not in (".", "..") and not name.endswith((".", " "))
            and not any(c in '/\\:<>"|?*' or ord(c) < 32 for c in name)
            and len(name.encode()) <= 255 and not PureWindowsPath(name).is_reserved())


def is_link(path):
    # On Windows a directory junction can leave the game folder just like a symlink.
    if os.name == "nt" and os.path.lexists(path):
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return path.is_symlink()


def child_path(folder, name):
    if not valid_name(name):
        raise HTTPException(422, "文件名无效")
    path = folder / name
    if is_link(path):
        raise HTTPException(422, "不能操作符号链接")
    return path


def directory(path):
    if is_link(path):
        raise HTTPException(422, "目录不能是符号链接")
    path.mkdir(exist_ok=True, parents=True)
    return path


def metadata(folder):
    level = child_path(folder, "level.dat")
    try:
        if not level.is_file() or level.stat().st_size > NBT_LIMIT:
            raise ValueError()
        data = NbtReader(level.read_bytes()).read()["Data"]
        gen = data.get("WorldGenSettings", {})
        version = data.get("Version", {})
        seed = gen.get("seed", data.get("RandomSeed"))
        return dict(name=str(data.get("LevelName") or folder.name),
                    mode=int(data.get("GameType", -1)), difficulty=int(data.get("Difficulty", -1)),
                    hardcore=bool(data.get("hardcore")), cheats=bool(data.get("allowCommands")),
                    seed=str(seed) if isinstance(seed, int) else "", version=str(version.get("Name", "")),
                    last_played=int(data.get("LastPlayed", 0)), time=int(data.get("Time", 0)))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, EOFError, zlib.error, OverflowError) as exc:
        raise HTTPException(422, "无法解析 level.dat") from exc


def tree(folder):
    pending = [folder]
    while pending:
        for path in pending.pop().iterdir():
            if is_link(path) or not (path.is_dir() or path.is_file()):
                raise HTTPException(422, "存档包含链接或特殊文件")
            yield path
            if path.is_dir():
                pending.append(path)


def check_idle(folder):
    """Probe Java Edition's session lock without modifying or creating it."""
    lock = child_path(folder, "session.lock")
    if not lock.exists():
        return
    if not lock.is_file():
        raise HTTPException(422, "无效的世界会话锁")
    try:
        with lock.open("rb") as handle:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBRLCK, 1)
            else:
                import fcntl
                fcntl.lockf(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError as exc:
        raise HTTPException(409, "世界正在使用或无法获取会话锁，请退出该世界后重试") from exc


def archive(folder, target):
    check_idle(folder)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as out:
        for path in tree(folder):
            out.write(path, path.relative_to(folder))


def extract(source, stage, importing):
    """Build the replacement privately. Publish only after all members validate."""
    try:
        with zipfile.ZipFile(source) as z:
            members = z.infolist()
            if importing and (len(members) > 5000 or sum(m.file_size for m in members) > IMPORT_LIMIT):
                raise HTTPException(422, "存档超过 5000 项或解压后超过 200 MB")
            for m in members:
                parts = m.orig_filename.removesuffix("/").split("/")
                if (not all(valid_name(p) for p in parts) or len(parts) > 128
                        or stat.S_IFMT(m.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise HTTPException(422, "压缩包内含无效路径或链接")
                dest = stage.joinpath(*parts)
                if m.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as inp, dest.open("xb") as out:
                    shutil.copyfileobj(inp, out, 1 << 20)
        root = stage
        if importing and not (stage / "level.dat").is_file():
            entries = list(stage.iterdir())
            if len(entries) == 1 and entries[0].is_dir():
                root = entries[0]
        metadata(root)
        return root
    except (zipfile.BadZipFile, RuntimeError, ValueError, EOFError, zlib.error,
            FileExistsError, IsADirectoryError, NotADirectoryError) as exc:
        raise HTTPException(422, "无效的世界压缩包") from exc


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            checksum.update(chunk)
    return checksum.hexdigest()


class WorldArchiveService:
    def __init__(self, db, draft):
        self.db = db
        self.draft = draft
        self.lock = threading.RLock()
        self.backup_root = Path(db.path).parent / "world_backups"
        with db.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS world_snapshots(
                id INTEGER PRIMARY KEY AUTOINCREMENT, world_id TEXT NOT NULL, world_name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '', file_name TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL, mods_json TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'manual')""")

    @property
    def saves(self):
        return directory(directory(spec.minecraft_dir()) / "saves")

    def world(self, name):
        path = child_path(self.saves, name)
        if name.startswith(".") or not path.is_dir() or not child_path(path, "level.dat").is_file():
            raise HTTPException(404, "存档不存在")
        return path

    def listing(self, screenshots):
        with self.db.connect() as c:
            counts = dict(c.execute("SELECT world_id,count(*) FROM world_snapshots GROUP BY world_id"))
        worlds = []
        for path in self.saves.iterdir():
            if path.name.startswith(".") or is_link(path) or not path.is_dir() or not valid_name(path.name):
                continue
            if not (path / "level.dat").is_file():
                continue
            try:
                info = metadata(path)
                size = sum(p.stat().st_size for p in tree(path) if p.is_file())
            except (HTTPException, OSError) as exc:
                info = dict(name=path.name, error=getattr(exc, "detail", "存档不可读"))
                size = 0
            icon = path / "icon.png"
            worlds.append(dict(id=path.name, **info, size_bytes=size, snapshots=counts.get(path.name, 0),
                               has_icon=not is_link(icon) and icon.is_file()))
        worlds.sort(key=lambda w: w.get("last_played", 0), reverse=True)
        return dict(worlds=worlds, stats=dict(worlds=len(worlds), snapshots=sum(counts.values()),
                    size_bytes=sum(w["size_bytes"] for w in worlds), screenshots=screenshots,
                    saves_path=str(self.saves)))

    def snapshot(self, path, user, note="", kind="manual"):
        target = directory(self.backup_root) / (uuid.uuid4().hex + ".zip")
        try:
            archive(path, target)
            checksum = digest(target)
            with self.db.connect() as c:
                row = c.execute("""INSERT INTO world_snapshots
                    (world_id,world_name,note,file_name,size_bytes,sha256,mods_json,created_at,kind)
                    VALUES(?,?,?,?,?,?,?,?,?)""", (path.name, metadata(path)["name"], note, target.name,
                    target.stat().st_size, checksum, json.dumps(self.draft(c, user)["mods"]),
                    int(time.time() * 1000), kind))
                return {"id": row.lastrowid, "sha256": checksum}
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def timeline(self, name):
        child_path(self.saves, name)
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM world_snapshots WHERE world_id=? ORDER BY id DESC", (name,))
            result = [dict(r) for r in rows]
        for record in result:
            record["mods"] = json.loads(record.pop("mods_json"))
        return result

    def backup(self, name, snap_id):
        child_path(self.saves, name)
        with self.db.connect() as c:
            row = c.execute("SELECT * FROM world_snapshots WHERE world_id=? AND id=?", (name, snap_id)).fetchone()
        if not row:
            raise HTTPException(404, "快照不存在")
        return row, child_path(directory(self.backup_root), row["file_name"])

    def restore(self, name, snap_id, user):
        path = self.world(name)
        row, backup = self.backup(name, snap_id)
        if not backup.is_file() or digest(backup) != row["sha256"]:
            raise HTTPException(422, "快照完整性校验失败")
        with tempfile.TemporaryDirectory(dir=self.saves, prefix=".restore-") as tmp:
            stage = directory(Path(tmp) / "new")
            extract(backup, stage, False)
            protection = self.snapshot(path, user, kind="auto_pre_restore")
            # Keep the previous directory outside temporary cleanup until the
            # replacement succeeds, including when a filesystem rename fails.
            previous = self.saves / (".previous-" + uuid.uuid4().hex)
            path.rename(previous)
            try:
                stage.rename(path)
            except BaseException:
                previous.rename(path)
                raise
            shutil.rmtree(previous)
        return {"protection_id": protection["id"]}

    def import_world(self, upload):
        filename = upload.filename or ""
        if not valid_name(filename) or not filename.lower().endswith(".zip"):
            raise HTTPException(422, "请选择 .zip 存档")
        with tempfile.TemporaryDirectory(dir=self.saves, prefix=".import-") as tmp:
            stage = directory(Path(tmp) / "files")
            root = extract(upload.file, stage, True)
            name = Path(filename).stem if root == stage else root.name
            if name.startswith(".") or not valid_name(name):
                raise HTTPException(422, "存档目录名无效")
            index = 1
            target = self.saves / name
            while os.path.lexists(target):
                index += 1
                target = child_path(self.saves, f"{name}-{index}")
            root.rename(target)
            return {"id": target.name}

    def demo(self, gallery):
        for index, (slug, name, seed) in enumerate((
            ("atlas-pine-bay", "松林入海口", -7309214051862137841),
            ("atlas-sunset-mesa", "赤砂观测站", 6521948306486324173),
        )):
            scene = demo_scene(index)
            path = self.saves / slug
            suffix = 1
            marker = ".blockatlas-demo"
            while os.path.lexists(path):
                if (not is_link(path) and path.is_dir() and not is_link(path / marker)
                        and (path / marker).is_file()):
                    break
                suffix += 1
                path = self.saves / f"{slug}-{suffix}"
            if not os.path.lexists(path):
                with tempfile.TemporaryDirectory(dir=self.saves, prefix=".demo-") as tmp:
                    world = directory(Path(tmp) / slug)
                    data = {"LevelName": (8, name), "DataVersion": (3, 3465),
                            "version": (3, 19133), "GameType": (3, index),
                            "Difficulty": (1, 3 if index == 0 else 1), "hardcore": (1, 0),
                            "allowCommands": (1, index), "Time": (4, 347200 + 89000 * index),
                            "LastPlayed": (4, int(time.time() * 1000) - index * 3600000),
                            "WorldGenSettings": (10, demo_generator(seed)),
                            "Version": (10, {"Name": (8, "1.20.1"), "Id": (3, 3465),
                                             "Series": (8, "main"), "Snapshot": (1, 0)})}
                    (world / "level.dat").write_bytes(NbtWriter().write({"Data": (10, data)}))
                    (world / marker).touch()
                    (directory(world / "region") / "r.0.0.mca").write_bytes(bytes(8192))
                    side = min(scene.width, scene.height)
                    left = (scene.width - side) // 2
                    top = (scene.height - side) // 2
                    resample = Image.Resampling.LANCZOS if side >= 256 else Image.Resampling.NEAREST
                    scene.crop((left, top, left + side, top + side)).resize((64, 64), resample).save(world / "icon.png")
                    world.rename(path)
            gallery.demo(slug, scene)


def demo_generator(seed):
    dimensions = {}
    for dim, settings, biome in (("overworld", "overworld", "overworld"),
                                 ("the_nether", "nether", "nether"), ("the_end", "end", None)):
        source = {"type": (8, "minecraft:the_end")}
        if biome:
            source = {"type": (8, "minecraft:multi_noise"), "preset": (8, "minecraft:" + biome)}
        generator = {"type": (8, "minecraft:noise"), "settings": (8, "minecraft:" + settings),
                     "biome_source": (10, source)}
        dimensions["minecraft:" + dim] = (10, {"type": (8, "minecraft:" + dim), "generator": (10, generator)})
    return {"seed": (4, seed), "generate_features": (1, 1), "bonus_chest": (1, 0),
            "dimensions": (10, dimensions)}


DEMO_ASSETS = ("iris-sunset.png", "iris-mountain.png")


def demo_scene(index):
    """Load a bundled HD Minecraft screenshot cropped to 16:9, or paint a pixel fallback."""
    asset = Path(__file__).resolve().parent / "web" / "images" / "mod-preview" / DEMO_ASSETS[index % len(DEMO_ASSETS)]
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
            green = rng.choice(("#83aa59", "#779f50", "#91b263")) if not index else rng.choice(("#dd9256", "#e8aa68", "#d18750"))
            draw.polygon([(x-7,y),(x,y-3),(x+7,y),(x,y+3)], fill=green)
            draw.polygon([(x-7,y),(x,y+3),(x,y+7),(x-7,y+4)], fill="#64764c" if not index else "#ab6346")
            draw.polygon([(x,y+3),(x+7,y),(x+7,y+4),(x,y+7)], fill="#475e40" if not index else "#8c5245")
            if rng.random() < .045 and 0 < x < shore - 10:
                draw.rectangle((x-1,y-13,x+1,y-1), fill="#674f39")
                if not index:
                    for rise, width in ((10,6),(15,4),(20,2)):
                        draw.rectangle((x-width,y-rise,x+width,y-rise+6), fill="#345e49")
                        draw.rectangle((x-width,y-rise,x,y-rise+4), fill="#4c7953")
                else:
                    draw.rectangle((x-2,y-15,x+1,y), fill="#547446")
                    draw.rectangle((x+2,y-10,x+4,y-7), fill="#65814b")
    return im


FORMATS = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}
EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class ScreenshotGalleryService:
    def __init__(self, app, db):
        self.uploads = app.state.uploads
        self.db = db

    @property
    def folder(self):
        return directory(directory(spec.minecraft_dir()) / "screenshots")

    def file(self, name):
        path = child_path(self.folder, name)
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            raise HTTPException(404, "截图不存在")
        return path

    def inspect(self, source, verify=False):
        try:
            with Image.open(source) as im:
                if im.format not in FORMATS:
                    raise ValueError()
                if verify and im.width * im.height > 25000000:
                    raise HTTPException(413, "图片不能超过 2500 万像素")
                mime, suffix = FORMATS[im.format]
                size = im.size
                if verify:
                    im.verify()
            if verify:
                source.seek(0)
                with Image.open(source) as im:
                    im.load()
            return size, mime, suffix
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise HTTPException(415, "不支持或已损坏的图片") from exc

    def listing(self):
        rows = []
        for path in self.folder.iterdir():
            if path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                self.file(path.name)
                (w, h), _, _ = self.inspect(path)
                info = path.stat()
            except (HTTPException, OSError):
                continue
            rows.append(dict(filename=path.name, width=w, height=h, size_bytes=info.st_size,
                             modified_at=int(info.st_mtime * 1000),
                             url=f"/api/worlds/screenshots/{quote(path.name, safe='')}/raw"))
        return sorted(rows, key=lambda r: r["modified_at"], reverse=True)

    def to_media(self, name, user):
        path = self.file(name)
        with path.open("rb") as f:
            raw = f.read((50 << 20) + 1)
        if len(raw) > 50 << 20:
            raise HTTPException(413, "图片不能超过 50 MB")
        _, mime, suffix = self.inspect(io.BytesIO(raw), verify=True)
        dest = self.uploads / (uuid.uuid4().hex + suffix)
        try:
            dest.write_bytes(raw)
            with self.db.connect() as c:
                mid = c.execute("""INSERT INTO media(user_id,filename,kind,mime,size,created_at)
                    VALUES(?,?,'image',?,?,?)""", (user["id"], dest.name, mime, len(raw), now())).lastrowid
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return dict(id=mid, kind="image", url=f"/api/media/{mid}", mime=mime, size=len(raw))

    def demo(self, slug, scene):
        path = self.folder / f"{slug}-demo.png"
        if not os.path.lexists(path):
            out = scene if scene.size == (1280, 720) else scene.resize(
                (1280, 720),
                Image.Resampling.LANCZOS if scene.width >= 640 else Image.Resampling.NEAREST,
            )
            with path.open("xb") as f:
                out.save(f, format="PNG")


class SnapshotNote(BaseModel):
    note: str = Field(default="", max_length=500)


def install(app, db, current, draft):
    worlds = WorldArchiveService(db, draft)
    gallery = ScreenshotGalleryService(app, db)
    router = APIRouter(prefix="/api/worlds", dependencies=[Depends(current)])

    @router.get("")
    def listing():
        with worlds.lock:
            return worlds.listing(len(gallery.listing()))

    @router.post("/demo")
    def demo():
        with worlds.lock:
            worlds.demo(gallery)
            return {"ok": True}

    @router.post("/import")
    def import_zip(file: UploadFile):
        with worlds.lock:
            return worlds.import_world(file)

    @router.get("/screenshots")
    def screenshots():
        return gallery.listing()

    @router.get("/screenshots/{filename}/raw")
    def raw(filename: str):
        path = gallery.file(filename)
        _, mime, _ = gallery.inspect(path)
        return FileResponse(path, media_type=mime)

    @router.post("/screenshots/{filename}/to-media", status_code=201)
    def media(filename: str, user=Depends(current)):
        return gallery.to_media(filename, user)

    @router.delete("/screenshots/{filename}")
    def delete_image(filename: str):
        gallery.file(filename).unlink(missing_ok=True)
        return {"ok": True}

    @router.get("/{world_id}/icon")
    def icon(world_id: str):
        path = child_path(worlds.world(world_id), "icon.png")
        if not path.is_file():
            raise HTTPException(404, "封面不存在")
        return FileResponse(path, media_type="image/png")

    @router.get("/{world_id}/snapshots")
    def snapshots(world_id: str):
        return worlds.timeline(world_id)

    @router.post("/{world_id}/snapshots")
    def snapshot(world_id: str, body: SnapshotNote | None = None, user=Depends(current)):
        with worlds.lock:
            return worlds.snapshot(worlds.world(world_id), user, body.note if body else "")

    @router.post("/{world_id}/snapshots/{snap_id}/restore")
    def restore(world_id: str, snap_id: int, user=Depends(current)):
        with worlds.lock:
            return worlds.restore(world_id, snap_id, user)

    @router.get("/{world_id}/snapshots/{snap_id}/download")
    def download(world_id: str, snap_id: int):
        _, path = worlds.backup(world_id, snap_id)
        if not path.is_file():
            raise HTTPException(404, "快照文件不存在")
        return FileResponse(path, filename=f"{world_id}-{snap_id}.zip")

    @router.delete("/{world_id}/snapshots/{snap_id}")
    def delete_snapshot(world_id: str, snap_id: int):
        with worlds.lock:
            _, path = worlds.backup(world_id, snap_id)
            with db.connect() as c:
                c.execute("DELETE FROM world_snapshots WHERE id=?", (snap_id,))
            path.unlink(missing_ok=True)
            return {"ok": True}

    @router.get("/{world_id}/export")
    def export(world_id: str):
        with worlds.lock:
            folder = worlds.world(world_id)
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as f:
                path = Path(f.name)
            try:
                archive(folder, path)
                return FileResponse(path, filename=world_id + ".zip", background=BackgroundTask(path.unlink))
            except BaseException:
                path.unlink(missing_ok=True)
                raise

    @router.delete("/{world_id}")
    def delete_world(world_id: str):
        with worlds.lock:
            folder = worlds.world(world_id)
            check_idle(folder)
            shutil.rmtree(folder)
            return {"ok": True}

    app.include_router(router)
