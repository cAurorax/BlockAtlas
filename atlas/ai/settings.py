"""Single user or community chat model, with optional image input."""

from __future__ import annotations

import base64
import io
import json
import os
import re
from dataclasses import dataclass, field, replace
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException
from PIL import Image
from pydantic import BaseModel, Field, SecretStr

from backend.auth.security import now
from backend.database.migrations import migration

from . import usage as ai_usage
from .providers import registry as providers
from .providers.registry import HOSTS

# Preserve the public model client used by routes, integrations and test doubles.
from .providers.transport import (
    DEFAULT_RESPONSE,
    DEFAULT_STREAM,
    request_message,
)
from .providers.transport import content_at as content_at
from .providers.transport import live_events as live_events
from .providers.transport import read_deltas as read_deltas
from .secrets import key_blob

Kind = Literal["text", "vision"]
OPENCODE_GO = providers.GO.url
DEFAULT_TEXT = providers.DEEPSEEK.url
GEMINI_TEXT_URL = providers.GEMINI.url
PATHS = {"/chat/completions", "/v1/chat/completions", "/compatible-mode/v1/chat/completions"}
KINDS = ("text", "vision")


class DirectoryInput(BaseModel):
    key: SecretStr = SecretStr("")
    auth_type: Literal["bearer", "x-api-key"] = "bearer"


class ModelOptions(BaseModel):
    supports_images: bool | None = None
    auth_type: Literal["bearer", "x-api-key"] = "bearer"
    extra_body: dict = Field(default_factory=dict)
    response_path: str = DEFAULT_RESPONSE
    stream_path: str = DEFAULT_STREAM


class SettingsInput(ModelOptions):
    url: str
    model: str
    key: SecretStr = SecretStr("")
    enabled: bool


@dataclass(repr=False)
class Config:
    model: str
    url: str
    key: str = field(repr=False)
    enabled: bool
    source: str
    shared_text: bool = False
    options: ModelOptions = field(default_factory=ModelOptions)

    def metadata(self):
        return {**self.options.model_dump(), "supports_images": supports_images(self)}

    def public(self, admin=False):
        result = {"enabled": self.enabled, "model": self.model, "supports_images": supports_images(self)}
        if self.shared_text:
            result["shared_text"] = True
        if admin:
            result.update(url=self.url, has_key=bool(self.key), source=self.source, **self.metadata())
        return result


# Explicit process-only defaults for the local development server. A normal
# server never tries to access the machine's OpenCode profile.
development_defaults: dict[str, Config] = {}


def supports_images(cfg):
    if cfg.options.supports_images is not None:
        return cfg.options.supports_images
    provider = providers.BY_URL.get(cfg.url)
    if provider and (known := provider.models.get(cfg.model)) is not None:
        return known
    # V4.1 Flash is multimodal. Legacy deepseek-chat/reasoner and V4 Flash
    # cannot be assumed to handle image_url just because the host matches.
    model = cfg.model.casefold().split("/")[-1]
    return (cfg.url == OPENCODE_GO or urlsplit(cfg.url).hostname == "api.deepseek.com") and (
        model == "deepseek-flash" or re.fullmatch(r"deepseek-v4[.-]1-flash(?:-\d+)?", model) is not None
    )


def environment(kind):
    if kind in development_defaults:
        return development_defaults[kind]
    if kind == "vision" and (text := development_defaults.get("text")) and supports_images(text):
        return replace(text, shared_text=True)
    if kind == "vision":
        model, url, key = (os.getenv("ATLAS_VISION_" + n, "").strip() for n in ("MODEL", "URL", "KEY"))
    elif os.getenv("GEMINI_MODEL", "").strip():
        model = os.environ["GEMINI_MODEL"].strip()
        key = os.getenv("GEMINI_API_KEY", "").strip()
        url = GEMINI_TEXT_URL
    else:
        model = os.getenv("DEEPSEEK_MODEL", "").strip()
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        url = DEFAULT_TEXT
    return Config(
        model,
        url,
        key,
        bool(model and key and url),
        "env" if (model or key or (kind == "vision" and url)) else "none",
    )


def validate_url(url, kind, allow_server_endpoint=True):
    # Only server operators (not API callers) may opt in to another HTTPS deployment URL.
    trusted = environment(kind).url
    try:
        u = urlsplit(url)
        region = re.fullmatch(
            r"[a-z0-9-]+\.(cn-beijing|ap-southeast-1|us-east-1)\.maas\.aliyuncs\.com", u.hostname or ""
        )
        basic = (
            u.scheme == "https"
            and u.hostname
            and not (u.username or u.password or u.query or u.fragment)
            and u.port in (None, 443)
        )
        supported = (u.hostname in HOSTS or region) and u.path in PATHS
        preset = kind == "text" and url in providers.BY_URL
        if basic and (supported or preset or (allow_server_endpoint and url == trusted)):
            return url
    except ValueError:
        pass
    raise HTTPException(422, "请输入支持平台的完整 HTTPS Chat Completions 地址。")


def image_config(cfg):
    """Compatibility view for consumers that request the old vision channel."""
    return replace(cfg, enabled=cfg.enabled and supports_images(cfg), shared_text=True)


def resolved(row, kind):
    env = environment(kind)
    if not row:
        return env
    # An environment reference remains bound to its explicitly configured endpoint.
    key = (
        (env.key if row["url"] == env.url else "")
        if row["inherit"]
        else key_blob(row["secret"], True).decode()
    )
    return Config(
        row["model"],
        row["url"],
        key,
        bool(row["onoff"] and row["model"] and row["url"] and key),
        "local",
        options=ModelOptions.model_validate_json(row["options"]),
    )


def community_config(con, kind):
    row = con.execute("SELECT * FROM ai_settings WHERE kind='text'").fetchone()
    cfg = resolved(row, "text")
    if kind == "vision":
        # Older standalone image-search installations can still use their env
        # endpoint when there is no chat configuration at all.
        if cfg.source == "none" and environment("vision").enabled:
            return environment("vision")
        return image_config(cfg)
    return cfg


def config(db, kind):
    with db.connect() as con:
        return community_config(con, kind)


def personal_row(con, kind, uid):
    return con.execute("SELECT * FROM player_ai_settings WHERE uid=? AND kind=?", (uid, kind)).fetchone()


def own_config(row):
    key = key_blob(row["secret"], True).decode() if row["secret"] else ""
    return Config(
        row["model"],
        row["url"],
        key,
        bool(row["onoff"] and key and row["model"] and row["url"]),
        "personal",
        options=ModelOptions.model_validate_json(row["options"]),
    )


def player_config(db, kind, uid, *, require_personal=False):
    with db.connect() as con:
        row = personal_row(con, "text", uid)
        if row is not None:
            cfg = own_config(row)
            return image_config(cfg) if kind == "vision" else cfg
        if require_personal:
            raise HTTPException(409, "请先保存并启用自己的模型，个人连接测试不会调用社区密钥。")
        return community_config(con, kind)


def player_metadata(db, kind, uid):
    cfg = player_config(db, kind, uid)
    if cfg.shared_text:
        return {
            **cfg.public(),
            "source": "text",
            "can_test": cfg.source == "personal",
            "has_personal": False,
            "has_key": False,
            "url": "",
        }
    personal = cfg.source == "personal"
    return {
        **cfg.public(),
        **(cfg.metadata() if personal else {}),
        "source": "personal" if personal else "community",
        "has_personal": personal,
        "has_key": bool(cfg.key) if personal else False,
        "url": cfg.url if personal else "",
    }


def valid_path(path):
    path = re.sub(r"\[(\d+)\]", r".\1", path.strip().removeprefix("$."))
    if len(path) > 256 or not re.fullmatch(r"[\w-]+(?:\.[\w-]+){0,15}", path):
        raise HTTPException(422, "响应路径请使用点分字段名和数组下标。")
    return path


def options_json(b, entered):
    opts = ModelOptions(**b.model_dump(include=set(ModelOptions.model_fields)))
    opts.response_path = valid_path(opts.response_path or DEFAULT_RESPONSE)
    opts.stream_path = valid_path(opts.stream_path or DEFAULT_STREAM)
    if set(opts.extra_body) & {
        "model",
        "messages",
        "stream",
        "tools",
        "tool_choice",
        "functions",
        "function_call",
    }:
        raise HTTPException(422, "额外参数不可覆盖模型、消息、工具或流式开关。")

    def validate(value, depth=0):
        if depth > 8:
            raise HTTPException(422, "额外参数嵌套过深。")
        if isinstance(value, dict):
            for name, child in value.items():
                tag = re.sub(r"[-_ ]", "", name).lower()
                if (
                    tag
                    in {
                        "key",
                        "token",
                        "headers",
                        "bearer",
                        "password",
                        "cookie",
                        "authorization",
                        "auth",
                        "secret",
                        "credentials",
                        "accesstoken",
                    }
                    or "apikey" in tag
                ):
                    raise HTTPException(422, "请将凭据仅填写在 API Key 栏。")
                validate(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                validate(child, depth + 1)
        elif isinstance(value, str) and (
            value.lower().startswith(("sk-", "bearer ")) or (entered and value == entered)
        ):
            raise HTTPException(422, "额外参数不可包含密钥。")

    validate(opts.extra_body)
    try:
        encoded = json.dumps(opts.model_dump(), ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError):
        raise HTTPException(422, "请填写有效的 JSON 参数。") from None
    if len(encoded.encode()) > 8192:
        raise HTTPException(422, "额外参数过长，请精简到 8 KB 内。")
    return encoded


def checked_key(value):
    entered = value.get_secret_value().strip()
    if len(entered) > 4096 or any(not 33 <= ord(ch) <= 126 for ch in entered):
        raise HTTPException(422, "密钥格式无效。")
    return entered


def checked_fields(b, kind, *, allow_server_endpoint):
    if kind != "text":
        raise HTTPException(410, "图片与视频画面已由聊天模型统一配置。")

    url = b.url.strip().rstrip("/")
    model = b.model.strip()
    entered = checked_key(b.key)
    if len(url) > 500 or (model and not providers.MODEL_ID.fullmatch(model)):
        raise HTTPException(422, "请填写有效的模型 ID 与地址。")
    if url:
        validate_url(url, kind, allow_server_endpoint)
    return url, model, entered, options_json(b, entered)


def request_chat(cfg, payload, timeout=30):
    text = request_message(cfg, payload, timeout).get("content")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(502, "服务商未返回文本")
    return text


@ai_usage.purpose("连接测试")
def probe(cfg, kind):
    if kind == "vision" and not supports_images(cfg):
        raise HTTPException(409, "当前模型不支持图片模态。")
    # Some reasoning models otherwise use the entire short probe for thinking.
    probe_opts = (
        {"thinking": {"type": "disabled"}}
        if cfg.url == OPENCODE_GO and cfg.model.startswith("deepseek-v4")
        else {}
    )
    is_gemini = cfg.url == GEMINI_TEXT_URL
    if kind == "vision":
        buf = io.BytesIO()
        Image.new("RGB", (96, 96), "#ff0000").save(buf, "PNG")
        src = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        content = [
            {
                "type": "text",
                "text": "Describe the dominant color in this image. Answer with a single English color word.",
            },
            {"type": "image_url", "image_url": {"url": src}},
        ]
        reply = request_chat(
            cfg,
            {
                **probe_opts,
                "messages": [{"role": "user", "content": content}],
                "max_tokens": 2048 if is_gemini else 256,
            },
        )
        if not re.search(r"\bred\b|红", reply, re.I):
            raise HTTPException(502, "模型返回了文本，但未能确认测试图的颜色，请核对视觉模型能力。")
    else:
        reply = request_chat(
            cfg,
            {
                **probe_opts,
                "messages": [{"role": "user", "content": 'Output JSON: {"ok":true}'}],
                "response_format": {"type": "json_object"},
                "max_tokens": 2048 if is_gemini else 128,
            },
        )
        try:
            parsed = json.loads(reply)
            if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
                parsed = parsed[0]
            if not isinstance(parsed, dict) or parsed.get("ok") is not True:
                raise ValueError()
        except (ValueError, AttributeError):
            raise HTTPException(502, "模型有响应，但未通过 JSON 输出测试。") from None


def test_connection(cfg, kind):
    probe(cfg, kind)
    if kind == "vision":
        return {"message": "已通过图片识别测试。"}
    if supports_images(cfg):
        probe(cfg, "vision")
        return {"message": "连接成功，文字和图片识别测试均已通过。"}
    return {"message": "连接成功，已通过文字生成测试。"}


def profile_id(url):
    return providers.BY_URL[url].id if url in providers.BY_URL else "custom"


def active_row(con, uid):
    if uid is None:
        return con.execute("SELECT * FROM ai_settings WHERE kind='text'").fetchone()
    return personal_row(con, "text", uid)


def retained_secret(con, uid, active, url):
    """Use the exact saved endpoint only. uid=None is the admin scope."""
    row = (
        active
        if active and active["url"] == url
        else con.execute("SELECT * FROM ai_provider_profiles WHERE uid IS ? AND url=?", (uid, url)).fetchone()
    )
    if row:
        inherit = uid is None and bool(row["inherit"])
        return row["secret"], inherit
    if uid is None and not active:
        env = environment("text")
        if env.url == url and env.key:
            return b"", True
    return b"", False


def profile_catalog(db, uid):
    saved = []
    with db.connect() as con:
        for row in con.execute("SELECT * FROM ai_provider_profiles WHERE uid IS ?", (uid,)):
            # Don't decrypt inactive keys to populate a selector.
            has_key = bool(row["secret"])
            if uid is None and row["inherit"]:
                env = environment("text")
                has_key = bool(env.key and env.url == row["url"])
            cfg = Config(
                row["model"],
                row["url"],
                "",
                bool(row["onoff"]),
                "local" if uid is None else "personal",
                options=ModelOptions.model_validate_json(row["options"]),
            )
            saved.append({**cfg.public(True), "has_key": has_key})
    return {"providers": [p.catalog() for p in providers.PROVIDERS.values()], "saved": saved}


def discover_models(db, uid, provider_id, body):
    provider = providers.PROVIDERS.get(provider_id)
    if not provider:
        raise HTTPException(404, "此供应商不提供模型目录。")
    key = checked_key(body.key)
    if not provider.public_list and not key:
        with db.connect() as con:
            secret, inherit = retained_secret(con, uid, active_row(con, uid), provider.url)
        if inherit:
            env = environment("text")
            key = env.key if provider.url == env.url else ""
        elif secret:
            key = key_blob(secret, True).decode()
    return {"models": providers.fetch_models(provider, key, body.auth_type)}


def store_profile(con, uid, b, fields):
    url, model, entered, options = fields
    active = active_row(con, uid)
    if entered:
        secret, inherit = key_blob(entered.encode()), False
    else:
        secret, inherit = retained_secret(con, uid, active, url)
    env = environment("text") if uid is None else None
    has_key = bool(secret or (inherit and env and env.url == url and env.key))
    if active:
        changing_key = active["url"] != url and (active["secret"] or (uid is None and active["inherit"]))
    else:
        changing_key = env and env.url != url and env.key
    if not has_key and changing_key:
        raise HTTPException(422, "切换地址时请填写对应供应商的密钥。")
    if b.enabled and not (url and model and has_key):
        raise HTTPException(422, "启用模型需要完整地址、模型 ID 与该供应商的 API Key。")

    # Keep the legacy active row for all existing chat/vision consumers. Swap
    # inactive profiles inside the same transaction, one slot per provider.
    slot = profile_id(url)
    con.execute("DELETE FROM ai_provider_profiles WHERE uid IS ? AND provider=?", (uid, slot))
    if not active and env and env.key:
        # Remember only the endpoint reference, never copy a process credential to disk.
        active = {
            "url": env.url,
            "model": env.model,
            "onoff": env.enabled,
            "secret": b"",
            "inherit": 1,
            "options": env.options.model_dump_json(),
        }
    if active and active["url"] and profile_id(active["url"]) != slot:
        con.execute(
            """INSERT OR REPLACE INTO ai_provider_profiles
            (uid,provider,url,model,onoff,secret,inherit,options) VALUES(?,?,?,?,?,?,?,?)""",
            (
                uid,
                profile_id(active["url"]),
                active["url"],
                active["model"],
                active["onoff"],
                active["secret"],
                int(active["inherit"]) if uid is None else 0,
                active["options"],
            ),
        )
    if uid is None:
        con.execute(
            """INSERT OR REPLACE INTO ai_settings(kind,model,url,onoff,secret,inherit,options)
            VALUES('text',?,?,?,?,?,?)""",
            (model, url, int(b.enabled), secret, int(inherit), options),
        )
    else:
        con.execute(
            """INSERT OR REPLACE INTO player_ai_settings(uid,kind,model,url,onoff,secret,options)
            VALUES(?,'text',?,?,?,?,?)""",
            (uid, model, url, int(b.enabled), secret, options),
        )


def forget_profile(db, uid, provider_id, actor=None):
    with db.connect() as con:
        deleted = con.execute(
            "DELETE FROM ai_provider_profiles WHERE uid IS ? AND provider=?", (uid, provider_id)
        )
        if not deleted.rowcount:
            raise HTTPException(409, "只能删除非当前供应商的已保存配置，请重新打开模型设置。")
        if actor is not None:
            con.execute(
                "INSERT INTO audit_logs(actor_id,action,target,created_at) VALUES(?,?,?,?)",
                (actor, "ai_provider_deleted", provider_id, now()),
            )
    return {"ok": True}


def initialize(con):
    # Check old column layouts only after taking the migration's writer lock.
    with migration(con, "ai_settings", 1) as apply:
        if not apply:
            return
        con.execute("""CREATE TABLE IF NOT EXISTS ai_settings(
        kind TEXT PRIMARY KEY,model TEXT NOT NULL,url TEXT NOT NULL,
        onoff INTEGER NOT NULL,secret BLOB NOT NULL,inherit INTEGER NOT NULL DEFAULT 0,
        options TEXT NOT NULL DEFAULT '{}')""")
        con.execute("""CREATE TABLE IF NOT EXISTS player_ai_settings(
        uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL,
        model TEXT NOT NULL,url TEXT NOT NULL,onoff INTEGER NOT NULL,secret BLOB NOT NULL,
        options TEXT NOT NULL DEFAULT '{}',PRIMARY KEY(uid,kind))""")
        con.execute("""CREATE TABLE IF NOT EXISTS ai_provider_profiles(
        uid INTEGER REFERENCES users(id) ON DELETE CASCADE, provider TEXT NOT NULL,
        url TEXT NOT NULL,model TEXT NOT NULL,onoff INTEGER NOT NULL,secret BLOB NOT NULL,
        inherit INTEGER NOT NULL DEFAULT 0,options TEXT NOT NULL)""")
        con.execute("""CREATE UNIQUE INDEX IF NOT EXISTS ai_provider_owner
                       ON ai_provider_profiles(COALESCE(uid,-1),provider)""")
        for table in ("ai_settings", "player_ai_settings"):
            columns = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            if "options" not in columns:
                con.execute(f"ALTER TABLE {table} ADD COLUMN options TEXT NOT NULL DEFAULT '{{}}'")


def install(app, db, current, admin):
    with db.connect() as con:
        initialize(con)

    @app.get("/api/ai/status")
    def status(u=Depends(current)):
        return {k: player_config(db, k, u["id"]).public() for k in KINDS}

    @app.get("/api/me/ai")
    def my_settings(u=Depends(current)):
        return {k: player_metadata(db, k, u["id"]) for k in KINDS}

    @app.get("/api/me/ai/providers")
    def me_providers(u=Depends(current)):
        return profile_catalog(db, u["id"])

    @app.post("/api/me/ai/providers/{provider_id}/models")
    def me_models(provider_id: str, body: DirectoryInput, u=Depends(current)):
        return discover_models(db, u["id"], provider_id, body)

    @app.delete("/api/me/ai/providers/{provider_id}")
    def me_forget(provider_id: str, u=Depends(current)):
        return forget_profile(db, u["id"], provider_id)

    @app.post("/api/me/ai/{kind}")
    def save_mine(kind: Kind, b: SettingsInput, u=Depends(current)):
        fields = checked_fields(b, kind, allow_server_endpoint=False)
        uid = u["id"]
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            store_profile(con, uid, b, fields)
        return player_metadata(db, kind, uid)

    @app.delete("/api/me/ai/{kind}")
    def reset_mine(kind: Kind, u=Depends(current)):
        with db.connect() as con:
            con.execute("DELETE FROM player_ai_settings WHERE uid=? AND kind=?", (u["id"], kind))
            if kind == "text":
                con.execute("DELETE FROM ai_provider_profiles WHERE uid IS ?", (u["id"],))
        return player_metadata(db, kind, u["id"])

    @app.post("/api/me/ai/{kind}/test")
    def test_mine(kind: Kind, u=Depends(current)):
        return test_connection(player_config(db, kind, u["id"], require_personal=True), kind)

    @app.get("/api/admin/ai")
    def get_settings(u=Depends(admin)):
        return {k: config(db, k).public(True) for k in KINDS}

    @app.get("/api/admin/ai/providers")
    def admin_providers(u=Depends(admin)):
        return profile_catalog(db, None)

    @app.post("/api/admin/ai/providers/{provider_id}/models")
    def admin_models(provider_id: str, body: DirectoryInput, u=Depends(admin)):
        return discover_models(db, None, provider_id, body)

    @app.delete("/api/admin/ai/providers/{provider_id}")
    def admin_forget(provider_id: str, u=Depends(admin)):
        return forget_profile(db, None, provider_id, u["id"])

    @app.post("/api/admin/ai/{kind}")
    def save(kind: Kind, b: SettingsInput, u=Depends(admin)):
        fields = checked_fields(b, kind, allow_server_endpoint=True)
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            store_profile(con, None, b, fields)
            con.execute(
                "INSERT INTO audit_logs(actor_id,action,target,created_at) VALUES(?,?,?,?)",
                (u["id"], "ai_config_saved", kind, now()),
            )
        return config(db, kind).public(True)

    @app.delete("/api/admin/ai/{kind}")
    def reset(kind: Kind, u=Depends(admin)):
        with db.connect() as con:
            con.execute("DELETE FROM ai_settings WHERE kind=?", (kind,))
            if kind == "text":
                con.execute("DELETE FROM ai_provider_profiles WHERE uid IS ?", (None,))
            con.execute(
                "INSERT INTO audit_logs(actor_id,action,target,created_at) VALUES(?,?,?,?)",
                (u["id"], "ai_config_reset", kind, now()),
            )
        return config(db, kind).public(True)

    @app.post("/api/admin/ai/{kind}/test")
    def test(kind: Kind, u=Depends(admin)):
        return test_connection(config(db, kind), kind)
