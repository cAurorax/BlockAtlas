"""Tool declarations, keyword validation and list sizes. No network or model I/O."""

import re

from fastapi import HTTPException

NUMERALS = dict(zip("一二两三四五六七八九十", (1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
MAX_ALTERNATIVES = 4


def _search_tool(name, description, query, *, batch=False, alternatives="其他英文搜索词"):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": query},
                    "alternatives": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": MAX_ALTERNATIVES,
                        "description": alternatives,
                    },
                    "count": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10,
                        "description": "按玩家明确要求的数量返回，未指定时默认 3，最多 10",
                    },
                },
                "required": ["query", "count"] if batch else ["query"],
            },
        },
    }


MOD_TOOL = _search_tool("recommend", "联网搜索 Modrinth，比较兼容的 Mod，只展示建议。", "简短英文玩法搜索词")
BATCH_TOOL = _search_tool(
    "preview_mod_batch",
    "按玩法批量搜索并预览加入草稿，单次最多 10 个，自动核验依赖和冲突。需要玩家确认。",
    "简短英文玩法搜索词",
    batch=True,
)
SHADER_TOOL = _search_tool(
    "recommend_shaders",
    "联网查找、推荐 Modrinth 光影包（Shader Pack），核验 Iris 和 1.20.1 正式版。只展示候选，不改草稿。",
    "光影项目名或单个英文关键词。可按标签 low、potato、vanilla-like、reflections、realistic、fantasy、shadows 搜索，泛推荐用 iris。",
    alternatives="其他风格或性能关键词，如 lightweight、vanilla。按项目名查找可省略。",
)
NEXT_TOOL = {
    "type": "function",
    "function": {
        "name": "next_batch",
        "description": "延续当前会话已有的 Mod 或光影推荐，优先筛选尚未展示的项目。只读，不修改草稿。",
        "parameters": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["mod", "shader"], "description": "省略则沿用最近一次推荐类型"},
                "count": {"type": "integer", "minimum": 1, "maximum": 10},
                "alternatives": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_ALTERNATIVES,
                                 "description": "追问新增偏好时立即检索的英文关键词。仅换一批时省略，沿用上次搜索。"},
            },
            "additionalProperties": False,
        },
    },
}
SEARCH_TOOLS = frozenset(t["function"]["name"] for t in (MOD_TOOL, SHADER_TOOL, BATCH_TOOL, NEXT_TOOL))
SHADER_RULES = (
    "\n首次查找或推荐光影包、按画风或配置筛选光影、索要光影链接时，调用 recommend_shaders，"
    "不用 Mod 搜索工具。按偏好给出互补关键词。延续已有推荐时优先用 next_batch。仅在要求加入已推荐的第几项时用 edit_pack 的 choose，"
    "不要把光影当 Mod 添加。按名称直接添加或移除光影仍用 add_shader 或 remove_shader。"
)


def search_term(raw):
    """Only send short project keywords to Modrinth and the visible tool log."""
    if not isinstance(raw, str):
        raise ValueError()
    term = raw.strip()
    if not 0 < len(term) <= 120 or re.search(
        r"[\x00-\x1f]|://|\bbearer\s+|\b(?:authorization|cookie|api[_-]?key|token|password)\s*[:=]|\bsk-[\w-]{10,}",
        term,
        re.I,
    ):
        raise ValueError()
    return term


def next_request(pools, args):
    if not isinstance(args, dict) or set(args) - {"kind", "count", "alternatives"}:
        raise ValueError()
    kind = args.get("kind", pools.get("last"))
    if kind not in ("mod", "shader") or kind not in pools:
        raise HTTPException(422, "这段对话还没有该类型的推荐，请先告诉我想找什么。")
    pool = pools[kind]
    count = args.get("count", pool["limit"])
    extra = args.get("alternatives", [])
    if type(count) is not int or not 1 <= count <= 10 or not isinstance(extra, list) or len(extra) > MAX_ALTERNATIVES:
        raise ValueError()
    return [("next_batch", (kind, [search_term(term) for term in extra]))], count


def recommendation_limit(text, count, *, maximum=5):
    """Honor a single explicit list size after the model has selected recommend.

    Avoid inferring intent from versions, ordinals, machine specs or compound
    requests. Those stay with the model, as do every search term and action.
    """
    sizes = re.findall(
        r"(?:推荐|搜索|搜|找|列出|给我|来|加入|添加|加上|加)\s*(\d{1,4}|[一二两三四五六七八九十])\s*(?:个|款|种|项)",
        text,
    )
    if len(sizes) == 1:
        count = int(NUMERALS.get(sizes[0], sizes[0]))
        if not 1 <= count <= 10:
            raise HTTPException(422, "一次可以筛选 1 至 10 项资源，请分批操作。草稿未修改。")
        return count
    return min(count, maximum)


def search_request(text, groups, *, operation="recommend", maximum=10):
    """Pool parallel keyword groups into one ranked list, never multiple edits."""
    queries = []
    total = 0
    for args in groups:
        if not isinstance(args, dict) or set(args) - {"query", "count", "alternatives"}:
            raise ValueError()
        count = args.get("count", 3)
        alternatives = args.get("alternatives", [])
        if (type(count) is not int or count < 1 or not isinstance(alternatives, list)
                or len(alternatives) > MAX_ALTERNATIVES):
            raise ValueError()
        queries.append([search_term(args["query"]), *map(search_term, alternatives)])
        total += count
    terms = list(dict.fromkeys(group[i] for i in range(MAX_ALTERNATIVES + 1) for group in queries if i < len(group)))
    limit = recommendation_limit(text, total, maximum=maximum)
    return [(operation, terms)], limit
