"""Device → community DTOs. This module has no filesystem or outbound HTTP access."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator


class LogExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: int = Field(ge=1, le=4_194_305)
    sha256: str = Field(pattern=r"^[a-f0-9]{12}$")
    evidence: dict = Field(repr=False)

    @model_validator(mode="after")
    def validate_snapshot(self):
        data = self.evidence
        if data.get("path") or len(json.dumps(data, ensure_ascii=False).encode()) > 65536:
            raise ValueError("日志摘要无效")
        if "selected_lines" in data:
            rows = data["selected_lines"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= 80:
                raise ValueError("选中日志行数无效")
        elif not isinstance(data.get("stats"), dict) or not isinstance(data["stats"].get("error_groups"), int):
            raise ValueError("缺少错误统计")
        return self


class DeviceSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    uid: int
    memory_mb: int = Field(default=4096, ge=1024, le=32768)
    memory_mode: Literal["manual", "auto"] = "auto"
    jvm: list[str] = Field(default_factory=list, max_length=256)
    log: LogExcerpt | None = None


class DeviceContext:
    """Read the current request only. No cloud registry of local paths or device tokens."""

    @staticmethod
    def settings(uid, context):
        from atlas.launch.settings import is_assistant_jvm_arg

        device = context.device if context else None
        if not device or device.uid != uid:
            raise HTTPException(409, "请从本机客户端读取启动配置")
        return {"memory_mode": device.memory_mode, "memory_mb": device.memory_mb,
                "jvm_args": " ".join(x for x in device.jvm if is_assistant_jvm_arg(x))}

    @staticmethod
    def log(uid, token, context):
        device = context.device if context else None
        if not device or device.uid != uid or not device.log:
            raise HTTPException(409, "请在本机重新选择启动日志")
        log = device.log
        return {"lines": log.lines, "sha256": log.sha256, "name": "本机日志"}, log.evidence


def register_cloud_device(app, db, current, draft):
    from atlas.packs.presets import snapshot_data

    app.state.device_context = DeviceContext()

    @app.get("/api/device/pack", tags=["device"])
    def pack(user=Depends(current)):
        """Return just this user's selected releases. Omit local paths, history and chat."""
        with db.connect() as c:
            c.execute("BEGIN")
            state = draft(c, user)
            if not state["mods"] and not state.get("shaders"):
                return {"mods": [], "pins": {}, "shaders": [], "shader_pins": {}, "locks": []}
            missing = [slug for slug in state["mods"] if slug not in state["pins"]]
            rows = c.execute("SELECT slug,data FROM resources WHERE slug IN (SELECT value FROM json_each(?))",
                             (json.dumps(missing),))
            catalog = {slug: json.loads(data) for slug, data in rows}
            shaders = app.state.shader_catalog(c, user["id"]) if state["shaders"] else {}
            result = snapshot_data(state, catalog, shaders, strict=False)
            origin = state.get("origin") or {}
            result["origin"] = {k: origin[k] for k in ("branch_id", "commit_id", "version_id") if k in origin}
            return result
