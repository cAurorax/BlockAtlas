"""Build the game, Java, Fabric and asset download plan from verified manifests."""

import json
from dataclasses import dataclass
from urllib.parse import urlsplit

from .. import spec

VERSIONS = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FABRIC = f"https://meta.fabricmc.net/v2/versions/loader/{spec.MINECRAFT_VERSION}/{spec.LOADER_VERSION}/profile/json"


@dataclass(frozen=True)
class File:
    path: str
    url: str
    sha1: str
    size: int
    executable: bool = False


@dataclass(frozen=True)
class InstallPlan:
    game: dict
    fabric: dict
    asset_index: bytes
    files: tuple[File, ...]


def plan(source, mcl):
    version = spec.MINECRAFT_VERSION
    versions = json.loads(source.official(VERSIONS))["versions"]
    desc = next((item for item in versions if item["id"] == version), None)
    if not desc:
        raise ValueError(f"找不到 Minecraft {version} 的版本清单")
    game = source.document(desc)
    if game["id"] != version:
        raise ValueError("Minecraft 清单版本不符")
    index = source.verified_bytes(game["assetIndex"])
    assets = json.loads(index)
    component = game["javaVersion"]["component"]
    platform = mcl.runtime._get_jvm_platform_string()
    runtimes = json.loads(source.official(mcl.runtime._JVM_MANIFEST_URL))
    available = runtimes.get(platform, {}).get(component)
    if not available:
        raise ValueError("当前系统没有相应的游戏 Java 运行时")
    java = source.document(available[0]["manifest"])
    fabric = json.loads(source.official(FABRIC))
    if fabric["id"] != spec.LAUNCH_VERSION or fabric["inheritsFrom"] != version:
        raise ValueError("Fabric 清单版本不符")
    # minecraft-launcher-lib resolves the client jar from the child id by
    # default. Fabric profiles inherit the vanilla jar without duplicating it.
    fabric["jar"] = version
    files = {}

    def add(path, desc, executable=False):
        file = File(path, desc["url"], desc["sha1"], desc.get("size", 0), executable)
        if files.setdefault(path, file) != file:
            raise ValueError("清单中的文件路径冲突")

    add(f"versions/{version}/{version}.jar", game["downloads"]["client"])
    logger = game["logging"]["client"]["file"]
    add("assets/log_configs/" + logger["id"], logger)
    # For 1.20.1, native libraries also have their own platform-filtered artifacts.
    for entry in game["libraries"]:
        if mcl.command.parse_rule_list(entry.get("rules", []), {}):
            artifact = entry["downloads"]["artifact"]
            add("libraries/" + artifact["path"], artifact)
    for lib in fabric["libraries"]:
        group, name, ver = lib["name"].split(":")
        relative = f"{group.replace('.', '/')}/{name}/{ver}/{name}-{ver}.jar"
        url = lib["url"].rstrip("/") + "/" + relative
        if urlsplit(url).netloc != "maven.fabricmc.net" or not url.startswith("https://"):
            raise ValueError("Fabric 仓库地址无效")
        digest = lib.get("sha1") or source.official(url + ".sha1").decode().strip()
        add("libraries/" + relative, {**lib, "url": url, "sha1": digest})
    for name, entry in java["files"].items():
        if entry["type"] == "file":
            add(
                f"runtime/{component}/{platform}/{component}/{name}",
                entry["downloads"]["raw"],
                entry["executable"],
            )
    for entry in assets["objects"].values():
        digest = entry["hash"]
        relative = f"{digest[:2]}/{digest}"
        add(
            "assets/objects/" + relative,
            {
                "url": "https://resources.download.minecraft.net/" + relative,
                "sha1": digest,
                "size": entry["size"],
            },
        )
    return InstallPlan(game, fabric, index, tuple(files.values()))
