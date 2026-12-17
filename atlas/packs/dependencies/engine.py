"""Pure graph analysis. Slugs identify projects, Fabric IDs identify runtime capabilities."""

from ..foundation import FABRIC_API, bundled, fabric_release
from .versions import matches


def components(meta):
    if meta.get("environment") != "server":
        yield meta
    for child in meta.get("nested", ()):
        yield from components(child)


def index(catalog):
    """Top-level files take precedence over bundled libraries and aliases."""
    ids = {}
    for key, entry in catalog.items():
        meta = entry.get("fabric")
        if not meta:
            ids.setdefault(key, (key, None))
            continue
        for mod in components(meta):
            for target in [mod["id"], *mod.get("provides", ())]:
                ids.setdefault(target, (key, mod["version"]))
    for key, entry in catalog.items():
        meta = entry.get("fabric")
        if meta and meta.get("environment") != "server":
            ids[meta["id"]] = (key, meta["version"])
    return ids


def analyze(catalog, mods, *, managed=True, java=None):
    from atlas.launch.spec import LOADER_VERSION, MINECRAFT_VERSION

    chosen = {key: bundled(catalog.get(key) or {}) for key in mods}
    if managed:
        chosen[FABRIC_API] = fabric_release()
    ids = index(chosen)
    for target, version in (
        ("minecraft", MINECRAFT_VERSION),
        ("fabricloader", LOADER_VERSION),
        ("java", java),
    ):
        ids[target] = (target, version)
    issues, pending, edges, seen = [], [], [], {}

    def title(key):
        return chosen.get(key, {}).get("title") or key

    def issue(kind, target, message, severity="error", constraint=None):
        issues.append(
            dict(
                kind=kind,
                source=key,
                target=target,
                message=message,
                severity=severity,
                constraint=constraint,
            )
        )

    def edge(target):
        if target != key and target not in ("minecraft", "fabricloader", "java"):
            edges.append((key, target))

    conflict_pairs = set()
    for key, entry in chosen.items():
        if managed and key == FABRIC_API:
            continue
        meta = entry.get("fabric")
        if key not in catalog or entry.get("missing"):
            issue("unknown", key, f"缺少组件 {key} 的版本信息，请重新选择")
            continue
        if not meta or meta.get("partial"):
            pending.append(key)
        if meta and meta.get("environment") == "server":
            issue("environment", key, f"{title(key)} 仅支持服务端")
            continue
        if meta:
            mid = meta["id"]
            if mid in seen:
                issue("duplicate", seen[mid], f"{title(key)} 和 {title(seen[mid])} 提供了重复的 Mod ID {mid}")
            seen[mid] = key
        covered, negative_ranges = set(), set()
        for mod in components(meta) if meta else ():
            if ids.get(mod["id"], (None,))[0] != key:
                continue
            label = f"{title(key)} {mod['version']}"
            for field in ("depends", "breaks", "recommends", "conflicts", "suggests"):
                for target, constraint in mod.get(field, {}).items():
                    other, installed = ids.get(target, (target, None))
                    if (
                        field == "depends"
                        and target not in ids
                        and target not in entry.get("required", ())
                        and (
                            mod.get("partial")
                            or any(not chosen.get(dep, {}).get("fabric") for dep in entry.get("required", ()))
                        )
                    ):
                        # A nested JAR may supply this ID. Never guess its Modrinth slug.
                        pending.append(key)
                        continue
                    if field in ("breaks", "conflicts") and installed is not None:
                        negative_ranges.add(other)
                    if field == "depends":
                        if installed is not None:
                            covered.add(other)
                        edge(other)
                    present = target in ids
                    if present and installed is None:
                        if target != "java" or field != "depends" or matches("17", constraint) is not True:
                            pending.append(key)
                        continue
                    result = matches(installed, constraint) if present else False
                    if result is None:
                        pending.append(key)
                        continue
                    negative = field in ("breaks", "conflicts")
                    if result != negative:
                        continue
                    desc = " 或 ".join(constraint) if isinstance(constraint, list) else constraint
                    current = f"（当前 {installed}）" if installed else "（未安装）"
                    relation = {
                        "depends": "需要",
                        "breaks": "不兼容",
                        "conflicts": "可能与以下版本冲突",
                        "recommends": "推荐",
                        "suggests": "可选",
                    }[field]
                    reason = f"{label} {relation} {target} {desc}{current}"
                    if field == "depends":
                        issue("version" if present else "missing", other, reason, constraint=constraint)
                    elif field == "breaks":
                        issue("conflict", other, reason, constraint=constraint)
                    else:
                        issue(field, other, reason, "info" if field == "suggests" else "warning", constraint)
        # API identifiers are not Fabric versions. An identified Fabric range
        # supersedes only the corresponding project pin, never unrelated edges.
        pins = entry.get("required_versions") or {}
        for other in dict.fromkeys([*(entry.get("required") or []), *pins]):
            if other in covered:
                continue
            edge(other)
            if other not in chosen:
                issue("missing", other, f"{title(key)} 缺少前置 {other}")
            elif pins.get(other) and chosen[other].get("id") != pins[other]:
                issue(
                    "version",
                    other,
                    f"{title(key)} 与所选的 {title(other)} 版本不兼容，需要发布版本 {pins[other]}",
                    constraint=pins[other],
                )
        for other in entry.get("conflicts") or []:
            wanted = (entry.get("incompatible_versions") or {}).get(other)
            if (
                other not in negative_ranges
                and other in chosen
                and (not wanted or chosen[other].get("id") == wanted)
            ):
                pair = frozenset((key, other))
                if pair not in conflict_pairs:
                    issue("conflict", other, f"{title(key)} 与 {title(other)} 存在声明冲突")
                    conflict_pairs.add(pair)
    errors = [i for i in issues if i["severity"] == "error"]
    pending = list(dict.fromkeys(pending))
    status = "blocked" if errors else "pending" if pending else "warning" if issues else "ok"
    return dict(status=status, issues=issues, pending=pending, requires=list(dict.fromkeys(edges)))


def errors(report):
    return [row for row in report["issues"] if row["severity"] == "error"]


def project(catalog):
    """Build graph UI fields without changing persisted API data."""
    report = analyze(catalog, catalog)
    result = {k: {**v, "required": [], "conflicts": []} for k, v in catalog.items()}
    for key, target in report["requires"]:
        result[key]["required"].append(target)
    for row in errors(report):
        if row["kind"] == "conflict":
            result[row["source"]]["conflicts"].append(row["target"])
    return result
