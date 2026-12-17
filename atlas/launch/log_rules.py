"""Local failure rules, rendering conflict detection and verdict review."""

from __future__ import annotations

import re

from .log_parser import ParsedLog

_RENDER_MODS = {
    "iris": "Iris",
    "sodium": "Sodium",
    "indium": "Indium",
    "sodium-extra": "Sodium Extra",
    "sodiumextra": "Sodium Extra",
    "reeses-sodium-options": "Reese's Sodium Options",
    "optifine": "OptiFine",
}
_RENDER_ID = re.compile(
    r"(?<![\w-])(" + "|".join(sorted(_RENDER_MODS, key=len, reverse=True)) + r")(?!\w)", re.I
)
_VERSION_MISMATCH = re.compile(
    r"\b(?:requires?|depends on)\b.*\b(?:wrong version|but|instead)\b"
    r"|\b(?:incompatible with|not compatible with|not supported by|version mismatch)\b"
    r"|(?:需要|要求).*?(?:错误的版本|但.*(?:安装了|版本为|存在))|版本.{0,12}(?:不兼容|冲突|不匹配)",
    re.I,
)
_HARD_REQUIREMENT = re.compile(
    r"\bHARD_(?:DEP(?:_NO_CANDIDATE)?|BREAK)\s+(\S+)\s+\S+\s+"
    r"\{(?:depends|breaks)\s+(\S+)\s+@\s+\[(?!\*\])[^\]}]+\]\}",
    re.I,
)
_LINKAGE = re.compile(
    r"\b(?:NoSuchMethodError|NoSuchFieldError|AbstractMethodError|IncompatibleClassChangeError)\b"
)


def _render_ids(line: str) -> list[str]:
    return list(dict.fromkeys(_RENDER_MODS[m.lower()] for m in _RENDER_ID.findall(line)))


def detect_render_conflict(parsed: ParsedLog, hide) -> dict | None:
    """Keep the strongest cross-mod evidence before group, stack and tail limits."""
    candidate = None
    for index, raw in enumerate(parsed.lines):
        # A launch command or a list of loaded mods is not a compatibility report.
        line = raw.strip()[:600]
        if line.startswith("command=") or "[CHAT]" in line or not _RENDER_ID.search(line):
            continue
        mods = _render_ids(line)
        if (
            len(mods) >= 2
            and parsed.line_levels.get(index + 1) not in ("TRACE", "DEBUG", "INFO")
            and _VERSION_MISMATCH.search(line)
            and re.search(r"\d+\.\d+", line)
            and not re.search(r"\bmissing\b|未安装|没有安装|OpenGL|GLFW", line, re.I)
        ):
            return {"kind": "version", "line": index + 1, "text": hide(line)}
        if candidate and candidate["kind"] == "constraint":
            continue
        for match in _HARD_REQUIREMENT.finditer(line):
            if all(mod.lower() in _RENDER_MODS for mod in match.groups()):
                candidate = {"kind": "constraint", "line": index + 1, "text": hide(match.group())}
        if not candidate and _LINKAGE.search(line):
            # Only blame a *pair* when a distinct mod is actually on this call stack.
            for raw_frame in parsed.lines[index + 1 : index + 7]:
                frame = raw_frame.strip()[:300]
                if not frame.startswith("at "):
                    break
                if set(_render_ids(frame)).difference(mods):
                    candidate = {"kind": "linkage", "line": index + 1, "text": hide(line + "\n" + frame)}
                    break
    return candidate


# --------------------------------------------------------------------------- #
# Local rule diagnosis (works without any model)
# --------------------------------------------------------------------------- #


RULES = (
    {
        "id": "java_version",
        "severity": "fatal",
        "hit": r"UnsupportedClassVersionError|class file version \d+|requires Java|"
        r"compiled by a more recent version of the Java Runtime",
        "symptom": "Java 版本不匹配",
        "cause": "游戏或某个 Mod 由更高版本的 Java 编译，当前选择的 Java 太旧。",
        "steps": (
            "在「启动游戏 → Java 运行环境」中改用 Java 17 或 21（1.20.1 推荐 17）。",
            "如果曾手动填写路径，删除后重新扫描本机 Java。",
        ),
    },
    {
        "id": "out_of_memory",
        "severity": "fatal",
        "hit": r"OutOfMemoryError|Java heap space|GC overhead limit exceeded|"
        r"Could not reserve enough space for object heap",
        "symptom": "内存不足",
        "cause": "JVM 最大堆不足以承载当前模组数量，或本机可用内存不足。",
        "steps": (
            "把内存分配改为「自动」，或手动调高 -Xmx（不要超过本机内存的 70%）。",
            "减少同时启用的 Mod 数量后重试。",
        ),
    },
    {
        "id": "missing_dependency",
        "severity": "fatal",
        "hit": r"HARD_DEP_NO_CANDIDATE|HARD_DEP |Mod resolution failed|"
        r"Some of your mods are incompatible|Incompatible mods found|"
        r"ModResolutionException|Unmet dependency|"
        r"Missing or unsupported mandatory dependencies|"
        r"depends on .* which is missing|Incompatible mod set",
        "symptom": "Mod 依赖缺失或版本不兼容",
        "cause": "整合包缺少必需前置，或某个 Mod 与其他 Mod 的版本不匹配。",
        "steps": (
            "按日志中的 Fix 提示补齐必需前置（如 fabric-api）。",
            "确认所有 Mod 都是 1.20.1 / Fabric 版本。",
        ),
    },
    {
        "id": "linkage",
        "severity": "fatal",
        "hit": _LINKAGE.pattern,
        "symptom": "运行时接口不匹配",
        "cause": "调用的方法、字段或类型与运行时提供的接口不一致，无法仅据此确定冲突的 Mod。",
        "steps": ("核对异常中引用的类、调用方及其依赖版本。",),
    },
    {
        "id": "mixin",
        "severity": "fatal",
        "hit": r"InvalidMixinException|MixinTransformerError|Mixin apply for .* failed|"
        r"Mixin apply failed|Mixin config .* could not be",
        "symptom": "Mixin 注入失败",
        "cause": "某个 Mod 的 Mixin 与游戏或其他 Mod 冲突，通常发生在多个优化 Mod 之间。",
        "steps": (
            "按日志中的 mod id 找到对应 Mod，先移除最近新增的 Mod 复测。",
            "避免同时安装功能重叠的优化类 Mod。",
        ),
    },
    {
        "id": "graphics",
        "severity": "error",
        "hit": r"GLFW error|Pixel format not accelerated|Failed to create window|"
        r"Couldn't set pixel format|(?:failed|unable) to (?:create|initiali[sz]e) (?:an? )?OpenGL"
        r"|(?:does not (?:appear to )?support|unsupported) OpenGL"
        r"|OpenGL (?:version |context )?(?:[\d.]+ )?(?:is )?(?:not supported|unsupported|initiali[sz]ation failed)",
        "symptom": "图形/显卡初始化失败",
        "cause": "显卡驱动、远程桌面环境或 OpenGL 版本不满足游戏要求。",
        "steps": (
            "更新显卡驱动，避免在远程桌面或虚拟机中启动。",
            "如果有独立显卡，确认游戏使用的是独立显卡。",
        ),
    },
    {
        "id": "main_class",
        "severity": "fatal",
        "hit": r"Could not find or load main class|"
        r"ClassNotFoundException: net\.fabricmc\.loader\.impl\.launch|"
        r"NoClassDefFoundError: net/minecraft/client/main/Main|"
        r"Error: Unable to access jarfile",
        "symptom": "游戏核心文件或加载器缺失",
        "cause": "版本的 jar/库文件不完整，或 Fabric 档案未正确安装。",
        "steps": (
            "在「启动游戏」页点「重新安装」以修复游戏本体与 Fabric 档案。",
            "确认安装目录没有被杀毒软件隔离文件。",
        ),
    },
    {
        "id": "native",
        "severity": "fatal",
        "hit": r"UnsatisfiedLinkError|Could not initialize class|"
        r"java\.lang\.Error: No (?:LWJGL|OpenAL)|Failed to locate library",
        "symptom": "本机库加载失败",
        "cause": "系统缺少运行库，或架构不匹配（如 32/64 位 Java 混用）。",
        "steps": (
            "使用 Mojang 自带运行时或 64 位 JDK 17 重新启动。",
            "检查安装目录是否被压缩包工具或杀毒软件改动。",
        ),
    },
    {
        "id": "offline_auth",
        "severity": "info",
        "benign": True,
        "hit": r"Failed to verify authentication|InvalidCredentialsException|"
        r"Failed to retrieve profile key pair|Could not authorize you against Realms|"
        r"Invalid session|Status: 401|Status: 403",
        "symptom": "离线模式认证提示（正常现象）",
        "cause": "使用离线用户名启动时没有正版会话，认证请求必然失败，不影响单人游戏。",
        "steps": ("无需处理；离线模式本来就没有正版登录。",),
    },
    {
        "id": "duplicate_mod",
        "severity": "error",
        "hit": r"Duplicate mods|duplicate mod|Duplicate fabric loader",
        "symptom": "重复安装 Mod",
        "cause": "mods 目录中存在同一 Mod 的多个版本。",
        "steps": ("打开 .minecraft/mods，删除同一 Mod 的旧版本 jar 后重试。",),
    },
)

EXIT_RULES = {
    -1073741819: {
        "symptom": "进程访问冲突 (0xC0000005)",
        "cause": "JVM 原生崩溃，常见于显卡驱动、Mod 原生代码或内存问题。",
        "steps": ("更新显卡驱动后重试。", "移除最近新增的 Mod 或光影再试。"),
    },
    -1073740791: {
        "symptom": "进程堆栈缓冲区异常 (0xC0000409)",
        "cause": "原生库触发了安全检测中断。",
        "steps": ("使用 Mojang 自带 Java 运行时启动。", "逐个禁用最近新增的 Mod 排查。"),
    },
}


def local_diagnosis(evidence: dict) -> dict:
    """Rule-based diagnosis with the same shape as the online result."""
    haystack_parts = []
    for group in evidence.get("errors", []):
        haystack_parts.extend(
            [group.get("signature", ""), group.get("first_line", "")] + list(group.get("stack") or [])
        )
    haystack_parts.extend(evidence.get("tail") or [])
    haystack = "\n".join(haystack_parts)

    causes = []
    steps: list[str] = []
    fatal = False
    benign_hits = []
    conflict = evidence.get("render_conflict")
    if conflict:
        text = conflict["text"]
        mods = "、".join(_render_ids(text))
        detail = {
            "version": "加载器明确报告了版本不匹配，请核对日志中的要求版本和已安装版本。",
            "constraint": "加载器无法满足版本约束，请检查依赖是否安装、版本是否在要求范围内。",
            "linkage": "跨 Mod 调用的接口与运行时不一致，可能是版本不匹配。仅凭堆栈无法确定应安装的版本。",
        }[conflict["kind"]]
        label = "版本冲突" if conflict["kind"] == "version" else "版本兼容性需核对"
        causes.append({"symptom": f"图形 Mod {label}（{mods}）", "cause": detail, "evidence": text})
        steps.append(f"核对 {mods} 与当前 Minecraft 和加载器的兼容范围，按日志要求调整版本后重试。")
        fatal = True
    for rule in RULES:
        if conflict and rule["id"] == "linkage" and conflict["kind"] == "linkage":
            continue
        if (
            conflict
            and rule["id"] == "missing_dependency"
            and not re.search(r"\b(?:which is missing|is not installed)\b|未安装|没有安装", haystack, re.I)
        ):
            continue
        if not re.search(rule["hit"], haystack, re.IGNORECASE):
            continue
        evidence_text = ""
        for line in haystack.split("\n"):
            if re.search(rule["hit"], line, re.IGNORECASE):
                evidence_text = line.strip()[:200]
                break
        if rule.get("benign"):
            benign_hits.append({"symptom": rule["symptom"], "evidence": evidence_text})
            continue
        causes.append(
            {
                "symptom": rule["symptom"],
                "cause": rule["cause"],
                "evidence": evidence_text,
            }
        )
        steps.extend(rule["steps"])
        if rule["severity"] == "fatal":
            fatal = True
        if len(causes) >= 5:
            break

    exit_code = evidence.get("meta", {}).get("exit_code")
    if isinstance(exit_code, int) and exit_code in EXIT_RULES:
        rule = EXIT_RULES[exit_code]
        causes.append(
            {
                "symptom": rule["symptom"],
                "cause": rule["cause"],
                "evidence": f"exit_code={exit_code}",
            }
        )
        steps.extend(rule["steps"])
        fatal = True

    levels = evidence.get("stats", {}).get("levels", {})
    hard = int(levels.get("ERROR", 0)) + int(levels.get("FATAL", 0))
    if fatal:
        severity = "fatal"
    elif hard and not benign_hits:
        severity = "error"
    elif hard and benign_hits:
        # Every ERROR-looking line is a known offline-mode artefact.
        severity = "ok"
    elif levels.get("WARN") and not benign_hits:
        severity = "warning"
    elif levels.get("WARN"):
        severity = "ok"
    elif isinstance(exit_code, int) and exit_code != 0:
        severity = "error"
    elif isinstance(exit_code, int):
        severity = "ok"
    else:
        severity = "unknown"

    steps = list(dict.fromkeys(steps))[:6]

    if causes:
        summary = "；".join(cause["symptom"] for cause in causes[:3])
    elif severity == "ok" and benign_hits:
        summary = "游戏正常启动；日志中的认证失败是离线模式的预期现象，不影响单人游戏。"
    elif severity == "ok":
        summary = "日志中未发现 ERROR 或 FATAL，游戏进程看起来正常结束。"
    else:
        summary = "日志中没有命中本地已知模式，建议配置文本模型做进一步分析。"

    if not causes and severity == "ok" and not benign_hits:
        steps = ["无需处理。若游戏未能进入主菜单，请配置文本模型做进一步分析。"]
    elif benign_hits and not causes:
        steps = ["无需处理：离线模式本来就没有正版会话。"]
    if not causes and severity == "ok":
        return {
            "mode": "本地规则",
            "severity": severity,
            "summary": summary[:400],
            "causes": [],
            "next_steps": steps[:6],
            "partial": False,
            "followup": None,
            "benign": benign_hits,
        }
    if not causes and severity != "ok":
        causes.append(
            {
                "symptom": "未命中本地规则",
                "cause": "日志含有异常信息，但不符合本地规则库的已知模式。",
                "evidence": (evidence.get("errors") or [{}])[0].get("signature", "")[:200],
            }
        )
    if not steps:
        steps = [
            "查看「错误分组」与日志尾部，定位第一个 ERROR/FATAL。",
            "配置文本模型后使用 AI 分析获得更完整的推断。",
        ]

    return {
        "mode": "本地规则",
        "severity": severity,
        "summary": summary[:400],
        "causes": causes[:6],
        "next_steps": steps[:6],
        "partial": False,
        "followup": None,
    }


BENIGN_PATTERNS = (
    r"InvalidCredentialsException",
    r"Failed to verify authentication",
    r"Status:\s*40[13]",
    r"Could not retrieve profile key pair",
    r"Failed to retrieve profile key pair",
    r"Could not authorize you against Realms",
    r"Invalid session",
)


def _benign(text: str) -> bool:
    return any(re.search(pattern, text or "", re.IGNORECASE) for pattern in BENIGN_PATTERNS)


def drop_benign_causes(result: dict, evidence: dict) -> dict:
    """Remove offline-mode artefacts the model still reported as causes."""
    if not evidence.get("meta", {}).get("offline_mode"):
        return result
    kept = []
    for cause in result.get("causes") or []:
        blob = " ".join(str(cause.get(key, "")) for key in ("symptom", "cause", "evidence"))
        if _benign(blob):
            continue
        kept.append(cause)
    removed = len(result.get("causes") or []) - len(kept)
    if not removed:
        return result
    result["causes"] = kept
    if not kept and result.get("severity") in ("error", "warning"):
        result["severity"] = "ok"
    result["benign_filtered"] = removed
    return result


def review_result(result: dict, evidence: dict) -> dict:
    """Correct a driver-only verdict only when the log directly contradicts it."""
    result = drop_benign_causes(result, evidence)
    if not evidence.get("render_conflict"):
        return result
    verdicts = [result["summary"], *(c["symptom"] + " " + c["cause"] for c in result["causes"])]
    if not all(re.search(r"显卡|图形|驱动|OpenGL|GLFW|GPU|driver", s, re.I) for s in verdicts):
        return result
    if any(_RENDER_ID.search(s) or re.search(r"\bmod[s]?\b|模组|依赖", s, re.I) for s in verdicts):
        return result
    local = local_diagnosis(evidence)
    if len(local["causes"]) == 1:
        result.update(
            severity=local["severity"],
            summary="本地规则复核：" + local["summary"],
            causes=local["causes"],
            next_steps=local["next_steps"],
        )
    return result
