"""Pack health scoring, diagnostics, and one-click fixes across 5 dimensions."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel

from . import postpacks
from .launch import java as launch_java
from .launch import memory as launch_memory
from .launch import mods_sync as launch_mods_sync
from .launch import runtime as launch_runtime
from .launch import settings as launch_settings

FUNCTION_GROUPS = {
    "小地图": {"xaeros-minimap", "journeymap"},
    "渲染优化": {"sodium", "optifabric"},
}
PERF_SLUGS = {"sodium", "lithium", "ferritecore", "entityculling", "immediatelyfast"}


class HealthFixInput(BaseModel):
    action: Literal["fix_deps", "add_perf", "auto_memory", "optimize_all"]


def _symmetric_conflicts(mods: list[str], cat: dict[str, dict]) -> list[tuple[str, str]]:
    mod_set = set(mods)
    pairs: set[tuple[str, str]] = set()
    for slug in mods:
        for other in (cat.get(slug) or {}).get("conflicts") or []:
            if other in mod_set:
                pair = tuple(sorted((slug, other)))
                pairs.add(pair)  # type: ignore[arg-type]
    return sorted(pairs)


def _missing_deps(mods: list[str], cat: dict[str, dict]) -> list[str]:
    mod_set = set(mods)
    missing: list[str] = []
    for slug in mods:
        for dep in (cat.get(slug) or {}).get("required") or []:
            if dep not in mod_set and dep not in missing:
                missing.append(dep)
    return missing


def evaluate_health(c, draft_fn, user) -> dict:
    s = draft_fn(c, user)
    mods = list(s.get("mods") or [])
    cat = {k: json.loads(v) for k, v in c.execute("SELECT slug,data FROM resources")}
    cat.update(s.get("pins") or {})

    issues: list[dict] = []

    # 1. Dependency integrity
    missing = _missing_deps(mods, cat)
    if not mods:
        dep_score = 0
        issues.append(
            {
                "id": "empty-pack",
                "severity": "warn",
                "dimension": "dependency",
                "title": "当前整合包草稿为空",
                "detail": "请先在「发现 Mod」或对话中添加玩法组件。",
            }
        )
    else:
        dep_score = max(15, 100 - 25 * len(missing))
        if missing:
            names = "、".join((cat.get(k) or {}).get("title", k) for k in missing[:4])
            issues.append(
                {
                    "id": "missing-deps",
                    "severity": "bad",
                    "dimension": "dependency",
                    "title": f"缺少 {len(missing)} 个必需前置依赖",
                    "detail": f"缺失：{names}，启动游戏时可能崩溃。",
                    "fix": {"action": "fix_deps", "label": "一键补齐前置"},
                }
            )

    # 2. Compatibility & overlap
    conflict_pairs = _symmetric_conflicts(mods, cat)
    overlap_groups: list[tuple[str, list[str]]] = []
    mod_set = set(mods)
    for group_name, group_slugs in FUNCTION_GROUPS.items():
        hit = sorted(mod_set & group_slugs)
        if len(hit) > 1:
            overlap_groups.append((group_name, hit))

    compat_score = max(10, 100 - 40 * len(conflict_pairs) - 15 * len(overlap_groups)) if mods else 0
    if conflict_pairs:
        pair_txt = "、".join(
            f"{(cat.get(a) or {}).get('title', a)} × {(cat.get(b) or {}).get('title', b)}"
            for a, b in conflict_pairs[:3]
        )
        issues.append(
            {
                "id": "declared-conflicts",
                "severity": "bad",
                "dimension": "compatibility",
                "title": f"存在 {len(conflict_pairs)} 组已声明冲突",
                "detail": f"冲突组合：{pair_txt}。",
                "fix": {"action": "open_conflicts", "label": "前往冲突图修复"},
            }
        )
    for group_name, hit in overlap_groups:
        titles = "、".join((cat.get(k) or {}).get("title", k) for k in hit)
        issues.append(
            {
                "id": f"overlap-{group_name}",
                "severity": "warn",
                "dimension": "compatibility",
                "title": f"同类「{group_name}」Mod 功能重叠",
                "detail": f"同时包含了 {titles}，建议只保留一款减少冗余开销。",
            }
        )

    # 3. Performance optimization
    if not mods:
        perf_score = 0
    else:
        perf_score = 45
        if "sodium" in mod_set:
            perf_score += 35
        if (mod_set - {"sodium"}) & PERF_SLUGS:
            perf_score += 15
        if len(mods) <= 20:
            perf_score += 5
        perf_score = min(100, perf_score)
        if "sodium" not in mod_set and "sodium" in cat:
            sodium_conflicts = set((cat.get("sodium") or {}).get("conflicts") or [])
            if not (sodium_conflicts & mod_set) and not any(
                "sodium" in ((cat.get(m) or {}).get("conflicts") or []) for m in mods
            ):
                issues.append(
                    {
                        "id": "missing-sodium",
                        "severity": "warn",
                        "dimension": "performance",
                        "title": "未包含核心渲染优化 Sodium",
                        "detail": "加入 Sodium 可显著提升帧率并降低卡顿。",
                        "fix": {"action": "add_perf", "label": "一键加入 Sodium"},
                    }
                )

    # 4. Runtime environment readiness
    runtime_score = 100
    inst_state = launch_runtime.install_state()
    sync_info = launch_mods_sync.sync_plan(c, draft_fn, user)
    user_settings = launch_settings.load_settings(c, user["id"])
    machine = launch_memory.machine_info()
    rec = launch_memory.recommend_memory(len(mods), machine)
    recommended_mb = int(rec["suggested_mb"])
    java_list = launch_java.java_catalog(c)
    has_java = bool(user_settings.get("java_path")) or bool(java_list)

    if inst_state.get("state") != "ready":
        runtime_score -= 20
    if mods and not sync_info.get("in_sync"):
        runtime_score -= 20
    if user_settings.get("memory_mode") == "manual" and int(user_settings.get("memory_mb") or 0) < recommended_mb:
        runtime_score -= 25
        issues.append(
            {
                "id": "low-memory",
                "severity": "warn",
                "dimension": "runtime",
                "title": f"手动分配内存（{user_settings['memory_mb']} MB）低于建议值",
                "detail": f"当前配置了 {len(mods)} 个 Mod，推荐至少 {recommended_mb} MB。",
                "fix": {"action": "auto_memory", "label": "切换智能自动内存"},
            }
        )
    if not has_java:
        runtime_score -= 15
    runtime_score = max(15, runtime_score)

    if inst_state.get("state") != "ready" or (mods and not sync_info.get("in_sync")):
        issues.append(
            {
                "id": "sync-or-runtime",
                "severity": "info",
                "dimension": "runtime",
                "title": "游戏本体或 Mod 尚未同步到启动目录",
                "detail": "可在「启动游戏」页一键安装本体并将草稿 Mod 同步到 .minecraft/mods。",
                "fix": {"action": "goto_launch", "label": "前往启动游戏同步"},
            }
        )

    # 5. Community reliability (fieldtests across draft mods)
    ok_total = 0
    fail_total = 0
    risky_mods: list[str] = []
    if mods:
        placeholders = ",".join("?" for _ in mods)
        rows = c.execute(
            f"SELECT slug, result, count(*) AS cnt FROM fieldtests WHERE slug IN ({placeholders}) GROUP BY slug, result",
            mods,
        ).fetchall()
        per_mod: dict[str, list[int]] = {}
        for r in rows:
            slug = r["slug"]
            cnt = int(r["cnt"])
            bucket = per_mod.setdefault(slug, [0, 0])
            if r["result"] == "成功":
                bucket[0] += cnt
                ok_total += cnt
            else:
                bucket[1] += cnt
                fail_total += cnt
        for slug, (ok_cnt, fail_cnt) in per_mod.items():
            total_m = ok_cnt + fail_cnt
            if total_m >= 2 and fail_cnt / total_m >= 0.35:
                risky_mods.append((cat.get(slug) or {}).get("title", slug))

    trial_records = ok_total + fail_total
    if not mods:
        reliability_score = 0
    elif trial_records == 0:
        reliability_score = 88
    else:
        raw_rate = round(100 * ok_total / trial_records)
        # Blend gently with baseline when sample count is small
        weight = min(1.0, trial_records / 4.0)
        reliability_score = round(88 * (1 - weight) + raw_rate * weight)

    if risky_mods:
        issues.append(
            {
                "id": "risky-community-mods",
                "severity": "warn",
                "dimension": "reliability",
                "title": "社区实测异常率较高预警",
                "detail": f"{'、'.join(risky_mods[:3])} 近期存在多次异常/未启动反馈，建议进游戏前留意日志。",
            }
        )

    score = round(
        dep_score * 0.25
        + compat_score * 0.25
        + perf_score * 0.20
        + runtime_score * 0.15
        + reliability_score * 0.15
    )
    if score >= 90:
        grade, verdict = "S", "状态极佳，依赖完整且兼容稳定，可直接导出或启动游玩"
    elif score >= 78:
        grade, verdict = "A", "整体健康，处理少量提示项后即可获得最佳体验"
    elif score >= 62:
        grade, verdict = "B", "存在需要注意的性能或环境隐患，建议先优化再启动"
    else:
        grade, verdict = "C", "存在严重依赖缺失或冲突风险，请先按建议修复"

    return {
        "score": score,
        "grade": grade,
        "verdict": verdict,
        "mod_count": len(mods),
        "dimensions": [
            {"key": "dependency", "label": "依赖完整度", "score": dep_score},
            {"key": "compatibility", "label": "兼容无冲突", "score": compat_score},
            {"key": "performance", "label": "性能优化度", "score": perf_score},
            {"key": "runtime", "label": "运行环境", "score": runtime_score},
            {"key": "reliability", "label": "实测口碑", "score": reliability_score},
        ],
        "issues": issues,
        "stats": {
            "missing_deps": len(missing),
            "conflict_pairs": len(conflict_pairs),
            "overlap_groups": len(overlap_groups),
            "synced": bool(sync_info.get("in_sync")),
            "recommended_mb": recommended_mb,
            "trial_records": trial_records,
        },
    }


def install(app, db, current, allmods, draft):
    @app.get("/api/pack/health")
    def get_health(u=Depends(current)):
        with db.connect() as c:
            return evaluate_health(c, draft, u)

    @app.post("/api/pack/health/fix")
    def fix_health(b: HealthFixInput, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s = draft(c, u)
            cat = {**allmods(c), **(s.get("pins") or {})}
            mods = list(s.get("mods") or [])
            locks = list(s.get("locks") or [])
            msg = ""

            if b.action == "fix_deps":
                added_deps: list[str] = []
                idx = 0
                while idx < len(mods):
                    slug = mods[idx]
                    idx += 1
                    for dep in (cat.get(slug) or {}).get("required") or []:
                        if dep in cat and dep not in mods:
                            mods.append(dep)
                            added_deps.append((cat.get(dep) or {}).get("title", dep))
                if not added_deps:
                    msg = "当前没有缺失的可补齐依赖"
                else:
                    s["history"] = (s.get("history") or [])[-29:] + [[list(s["mods"]), list(s.get("locks") or [])]]
                    s["mods"] = mods
                    s["locks"] = locks
                    s["last"] = "健康体检一键补齐前置：" + "、".join(added_deps[:4])
                    c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)", (u["id"], json.dumps(s)))
                    msg = s["last"]

            elif b.action == "add_perf":
                if "sodium" not in cat:
                    raise HTTPException(404, "资源库暂未收录 Sodium")
                if "sodium" in mods:
                    msg = "Sodium 已在草稿中"
                else:
                    candidate = [*mods, "sodium"]
                    for dep in (cat.get("sodium") or {}).get("required") or []:
                        if dep in cat and dep not in candidate:
                            candidate.append(dep)
                    if _symmetric_conflicts(candidate, cat):
                        raise HTTPException(422, "加入 Sodium 会与当前草稿内 Mod 冲突")
                    s["history"] = (s.get("history") or [])[-29:] + [[list(s["mods"]), list(s.get("locks") or [])]]
                    s["mods"] = candidate
                    s["locks"] = locks
                    s["last"] = "健康体检一键加入性能优化 Sodium"
                    c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)", (u["id"], json.dumps(s)))
                    msg = s["last"]

            elif b.action == "auto_memory":
                c.executescript(launch_settings.SCHEMA)
                launch_settings.ensure_columns(c)
                cur = launch_settings.load_settings(c, u["id"])
                cur["memory_mode"] = "auto"
                launch_settings.save_settings(c, u["id"], cur)
                msg = "已切换为智能自动内存分配"

            elif b.action == "optimize_all":
                notes: list[str] = []
                orig_mods = list(mods)
                idx = 0
                added_deps: list[str] = []
                while idx < len(mods):
                    slug = mods[idx]
                    idx += 1
                    for dep in (cat.get(slug) or {}).get("required") or []:
                        if dep in cat and dep not in mods:
                            mods.append(dep)
                            added_deps.append((cat.get(dep) or {}).get("title", dep))
                if added_deps:
                    notes.append("补齐前置 " + "、".join(added_deps[:3]))
                if "sodium" in cat and "sodium" not in mods:
                    candidate = [*mods, "sodium"]
                    for dep in (cat.get("sodium") or {}).get("required") or []:
                        if dep in cat and dep not in candidate:
                            candidate.append(dep)
                    if not _symmetric_conflicts(candidate, cat):
                        mods = candidate
                        notes.append("加入 Sodium")
                if mods != orig_mods:
                    s["history"] = (s.get("history") or [])[-29:] + [[orig_mods, list(s.get("locks") or [])]]
                    s["mods"] = mods
                    s["locks"] = locks
                    s["last"] = "健康体检一键优化：" + "；".join(notes)
                    c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)", (u["id"], json.dumps(s)))

                c.executescript(launch_settings.SCHEMA)
                launch_settings.ensure_columns(c)
                cur = launch_settings.load_settings(c, u["id"])
                rec_mb = int(launch_memory.recommend_memory(len(mods), launch_memory.machine_info())["suggested_mb"])
                if cur.get("memory_mode") == "manual" and int(cur.get("memory_mb") or 0) < rec_mb:
                    cur["memory_mode"] = "auto"
                    launch_settings.save_settings(c, u["id"], cur)
                    notes.append("切换智能内存")
                msg = ("已完成一键优化：" + "；".join(notes)) if notes else "草稿配置已是最优，如需游玩可前往「启动游戏」同步目录"

            return {
                "ok": True,
                "message": msg,
                "draft": postpacks.with_diff(s),
                "health": evaluate_health(c, draft, u),
            }
