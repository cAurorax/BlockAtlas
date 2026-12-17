"""Read-only Java 1.20.1 search, with optional local index and CPU inference."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from importlib.util import find_spec

from .paths import FILES, JAVA, LEXICAL, RECIPES, ROOT

__all__ = ["FILES", "JAVA", "LEXICAL", "RECIPES", "ROOT", "available", "lookup"]

# Keep all three SQLite handles on their owner thread and reuse the CPU session.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vanilla-wiki")


def available():
    return all(p.is_file() for p in FILES) and all(
        find_spec(name) for name in ("numpy", "onnxruntime", "sqlite_vec", "tokenizers")
    )


@lru_cache(maxsize=1)
def _index():
    from .hybrid import Hybrid
    if not available():
        raise RuntimeError("未安装原版 Wiki 索引或检索依赖。")
    return Hybrid()


def _lookup(query):
    return _index().lookup(query)


def lookup(query):
    future = _worker.submit(_lookup, query)
    try:
        return future.result(timeout=20)
    finally:
        future.cancel()
