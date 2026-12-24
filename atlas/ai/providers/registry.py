"""Trusted chat endpoints and their OpenAI-compatible model directories."""
from __future__ import annotations

import json
import re
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException as HTTPError

from fastapi import HTTPException

MODEL_ID = re.compile(r"[A-Za-z0-9._:/-]{1,160}")
NON_CHAT = re.compile(r"(?:^|[-/_.])(embedding[s]?|rerank(?:er)?|whisper|tts|dall-e|moderation|"
                      r"realtime|audio|image|transcribe|sora|imagen|veo|bge|speech)(?:[-/_.]|$)", re.I)


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    base: str
    # None means the model's image input capability has not been confirmed.
    models: dict[str, bool | None]
    public_list: bool = False

    @property
    def url(self):
        return self.base + "/chat/completions"

    def catalog(self):
        return {"id": self.id, "name": self.name, "url": self.url, "public_list": self.public_list,
                "models": [{"id": model, "images": images} for model, images in self.models.items()]}


QWEN = {"qwen-plus": None, "qwen-flash": None, "qwen-max": None, "qwen-vl-plus": True}
GO = Provider("opencode-go", "OpenCode Go", "https://opencode.ai/zen/go/v1",
              {"deepseek-v4.1-flash": True, "deepseek-v4-pro": False, "glm-5.3-flash": True}, True)
DEEPSEEK = Provider("deepseek", "DeepSeek", "https://api.deepseek.com",
                    {"deepseek-flash": True, "deepseek-v4-pro": False})
GEMINI = Provider("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
                  {"gemini-3.5-flash": True, "gemini-3.5-flash-lite": True, "gemini-3.8-flash": True})
PROVIDERS = {p.id: p for p in (
    GO, DEEPSEEK,
    Provider("openai", "OpenAI", "https://api.openai.com/v1",
             {"gpt-4.1-mini": True, "gpt-4.1": True, "gpt-5-mini": True, "gpt-5": True}),
    GEMINI,
    Provider("dashscope", "阿里云百炼（北京）", "https://dashscope.aliyuncs.com/compatible-mode/v1", QWEN),
    Provider("dashscope-intl", "阿里云百炼（新加坡）", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", QWEN),
    Provider("dashscope-us", "阿里云百炼（美国）", "https://dashscope-us.aliyuncs.com/compatible-mode/v1", QWEN),
    Provider("siliconflow", "硅基流动", "https://api.siliconflow.cn/v1",
             {"Qwen/Qwen3-32B": False, "Pro/deepseek-ai/DeepSeek-R1": False}),
    Provider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1",
             {"openai/gpt-4.1-mini": True, "openai/gpt-4.1": True, "google/gemini-3.5-flash": True}, True),
    Provider("opencode-zen", "OpenCode Zen", "https://opencode.ai/zen/v1",
             {"deepseek-v4.1-flash": True, "deepseek-v4-pro": False, "big-pickle": False}, True),
)}
BY_URL = {p.url: p for p in PROVIDERS.values()}


HOSTS = {"api.deepseek.com", "api.openai.com", "generativelanguage.googleapis.com",
         "dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com", "dashscope-us.aliyuncs.com"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def auth_headers(url, key, auth_type):
    headers = {}
    if key:
        if auth_type == "x-api-key":
            headers["X-API-Key"] = key
        else:
            headers["Authorization"] = "Bearer " + key
    if url == GO.url:
        headers.update({"User-Agent": "BlockAtlas/1.0", "X-OpenCode-Session": "ses_" + secrets.token_hex(16)})
    return headers


def model_info(provider, model, row):
    def mapping(value):
        return value if isinstance(value, dict) else {}

    info = {"id": model, "images": provider.models.get(model)}
    arch = mapping(row.get("architecture"))
    inputs = arch.get("input_modalities")
    outputs = arch.get("output_modalities")
    context = row.get("context_length")
    params = row.get("supported_parameters")
    tools = "tools" in params if isinstance(params, list) else None
    if provider.id in {"opencode-go", "opencode-zen"}:
        # OpenCode mixes multiple wire formats in a single directory. The
        # advertised endpoint is metadata only, never a request destination.
        api = mapping(row.get("api"))
        if row.get("type", "chat") != "chat" or (api and "chat-completions" not in api):
            return None
        modalities = mapping(row.get("modalities"))
        inputs, outputs = modalities.get("input"), modalities.get("output")
        tools = mapping(mapping(row.get("capabilities")).get("tools")).get("supported")
        context = mapping(row.get("limit")).get("context")
    if isinstance(outputs, list) and "text" not in outputs:
        return None
    if isinstance(inputs, list) and inputs:
        info["images"] = any(isinstance(v, str) and v.split("/")[0] == "image" for v in inputs)
    if isinstance(tools, bool):
        info["tools"] = tools
    if type(context) is int and 0 < context < 10**10:
        info["context"] = context
    return info


def parse_models(provider, data, key):
    rows = data.get("data") if isinstance(data, dict) and "error" not in data else None
    if not isinstance(rows, list):
        raise ValueError()
    results = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        model = row["id"].strip()
        if provider == GEMINI:
            model = model.removeprefix("models/")
        if (not MODEL_ID.fullmatch(model) or NON_CHAT.search(model) or model in results
                or (key and key in model)):
            continue
        info = model_info(provider, model, row)
        if info is None:
            continue
        results[model] = info
        if len(results) >= 2000:
            break
    if not results:
        raise HTTPException(502, "供应商没有返回可选的对话模型。")
    return list(results.values())


def fetch_models(provider, key, auth_type):
    # Directory URLs only come from the registry. Never forward a credential
    # to a public catalog, a user-supplied URL or a redirect target.
    if provider.public_list:
        key = ""
    elif not key:
        raise HTTPException(422, "请先填写此供应商的 API Key，再刷新模型列表。")
    headers = {"Accept": "application/json", "User-Agent": "BlockAtlas/1.0",
               **auth_headers(provider.url, key, auth_type)}
    req = urllib.request.Request(provider.base + "/models", headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError()
        return parse_models(provider, json.loads(raw), key)
    except urllib.error.HTTPError as exc:
        reasons = {401: "密钥未通过认证", 403: "无权读取模型列表", 404: "此接口不提供模型列表",
                   429: "请求过于频繁，请稍后重试"}
        reason = reasons.get(exc.code, "读取模型列表失败")
        raise HTTPException(502, f"供应商返回 {exc.code}，{reason}。") from None
    except (OSError, HTTPError, ValueError, RecursionError):
        raise HTTPException(502, "无法读取供应商的模型列表，请检查网络或稍后重试。") from None
