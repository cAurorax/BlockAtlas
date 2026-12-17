"""Build the client JAR with JDK 17 and an installed BlockAtlas 1.20.1 instance."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / "build/fabric"
OUT = HERE.parent / "atlas/launch/blockatlas-chat.jar"
MAVEN = "https://maven.fabricmc.net/net/fabricmc/"
YARN = MAVEN + "yarn/1.20.1+build.10/yarn-1.20.1+build.10-v2.jar"
REMAPPER = MAVEN + "tiny-remapper/0.11.2/tiny-remapper-0.11.2-fat.jar"
API = "https://cdn.modrinth.com/data/P7dR8mSH/versions/rvI2dfzR/fabric-api-0.92.12%2B1.20.1.jar"


def dependency(name, url, digest):
    path = CACHE / name
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    else:
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    if not path.exists():
        path.write_bytes(data)
    return path


def jar(path, files):
    with zipfile.ZipFile(path, "w") as output:
        for name, data in sorted(files.items()):
            output.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)


def verify_client(path):
    """Check the distributed artifact against the tracked resources and JVM target."""
    resources = HERE / "resources"
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if len(names) != len(archive.namelist()) or archive.testzip():
            raise ValueError("Duplicate or damaged JAR entries")
        for file in resources.rglob("*"):
            if file.is_file():
                name = file.relative_to(resources).as_posix()
                if archive.read(name).replace(b"\r\n", b"\n") != file.read_bytes().replace(b"\r\n", b"\n"):
                    raise ValueError(f"Stale resource: {name}")
        meta = json.loads(archive.read("fabric.mod.json"))
        if meta["environment"] != "client" or meta["depends"]["minecraft"] != "1.20.1":
            raise ValueError("Expected a Minecraft 1.20.1 client mod")
        entry = meta["entrypoints"]["client"][0].replace(".", "/") + ".class"
        sources = HERE / "src"
        expected = {p.relative_to(sources).with_suffix(".class").as_posix() for p in sources.rglob("*.java")}
        missing = (expected | {entry}) - names
        if missing:
            raise ValueError(f"Missing classes: {sorted(missing)}")
        for name in names:
            if name.endswith(".class") and archive.read(name)[:8] != bytes.fromhex("cafebabe0000003d"):
                raise ValueError(f"Expected Java 17 bytecode: {name}")


def publish(entries, target):
    # Stage on the destination volume so a failed build leaves the last client intact.
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        jar(staged, entries)
        verify_client(staged)
        staged.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("minecraft", type=Path)
    parser.add_argument("--jdk", type=Path, default=os.getenv("JAVA_HOME"))
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    javac = shutil.which("javac")
    if not args.jdk and not javac:
        parser.error("JDK 17 required. Set JAVA_HOME or pass --jdk.")
    jdk = args.jdk / "bin" if args.jdk else Path(javac).parent
    mc = args.minecraft.resolve()
    libs = mc / "libraries"
    CACHE.mkdir(parents=True, exist_ok=True)
    tiny = dependency("remap.jar", REMAPPER, "0376b17b92f858956e018da672affb5485c18085db681f9547664996e82b6688")
    yarn = dependency("yarn.jar", YARN, "5444b470f35b892862908bb27314c0b5b325369fd60896d8d809e635d5371bea")
    api = dependency("api.jar", API, "4197ff4fbdac13cffccd267c1bc59e9fbabb2b5683a9d5f8023f4b5ea16a1c1e")
    mappings = CACHE / "yarn.tiny"
    with zipfile.ZipFile(yarn) as archive:
        mappings.write_bytes(archive.read("mappings/mappings.tiny"))

    def remap(src, dst, before, after, *cp, mapping=mappings):
        dst.unlink(missing_ok=True)
        subprocess.run([jdk / "java", "-Xmx1200m", "-XX:ActiveProcessorCount=4", "-jar", tiny,
                        src, dst, mapping, before, after, *cp], check=True)

    client = mc / ".fabric/remappedJars/minecraft-1.20.1-0.19.4/client-intermediary.jar"
    named, events = CACHE / "named.jar", CACHE / "events.jar"
    if not named.exists() or not events.exists():
        if not client.exists():
            client = CACHE / "intermediary.jar"
            mapping = CACHE / "loader.tiny"
            with zipfile.ZipFile(libs / "net/fabricmc/intermediary/1.20.1/intermediary-1.20.1.jar") as archive:
                mapping.write_bytes(archive.read("mappings/mappings.tiny"))
            remap(mc / "versions/1.20.1/1.20.1.jar", client, "official", "intermediary", mapping=mapping)
        remap(client, named, "intermediary", "named")
        import io
        classes = {}
        with zipfile.ZipFile(api) as bundle:
            for module in ("fabric-api-base", "fabric-key-binding-api-v1", "fabric-lifecycle-events-v1"):
                with zipfile.ZipFile(io.BytesIO(bundle.read(f"META-INF/jars/{module}-0.92.12.jar"))) as part:
                    classes.update({n: part.read(n) for n in part.namelist() if n.endswith(".class")})
        jar(CACHE / "modules.jar", classes)
        remap(CACHE / "modules.jar", events, "intermediary", "named", client)
    if args.prepare:
        return
    with tempfile.TemporaryDirectory() as tmp:
        cp = [named, events, *sorted(p for p in libs.rglob("*.jar") if "natives-" not in p.name)]
        subprocess.run([jdk / "javac", "-proc:none", "--release", "17", "-encoding", "UTF-8",
                        "-cp", os.pathsep.join(map(str, cp)), "-d", tmp, *sorted((HERE / "src").rglob("*.java"))],
                       check=True)
        jar(CACHE / "classes.jar", {p.relative_to(tmp).as_posix(): p.read_bytes()
                                   for p in Path(tmp).rglob("*.class")})
        mapped = CACHE / "mapped.jar"
        remap(CACHE / "classes.jar", mapped, "named", "intermediary", named, events)
        with zipfile.ZipFile(mapped) as z:
            entries = {n: z.read(n) for n in z.namelist() if n.endswith(".class")}
        resources = HERE / "resources"
        entries.update({p.relative_to(resources).as_posix(): p.read_bytes()
                        for p in resources.rglob("*") if p.is_file()})
        publish(entries, OUT)
        print(OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
