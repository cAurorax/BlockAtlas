"""Read-only Java 1.20.1 search, with optional local index and CPU inference."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from importlib.util import find_spec
from logging import getLogger
from sqlite3 import OperationalError

from .paths import FILES, JAVA, LEXICAL, RECIPES, ROOT

__all__ = ["FILES", "JAVA", "LEXICAL", "RECIPES", "ROOT", "available", "lookup", "vector_dependencies"]

# Keep all three SQLite handles on their owner thread and reuse the CPU session.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vanilla-wiki")


def available():
    """Keyword and recipe search only need SQLite and the three databases."""
    return all(path.is_file() for path in (JAVA, LEXICAL, RECIPES))


def vector_dependencies():
    return all(find_spec(name) for name in ("numpy", "onnxruntime", "sqlite_vec", "tokenizers"))


@lru_cache(maxsize=1)
def _index():
    from .hybrid import Hybrid
    if not available():
        raise RuntimeError("未安装原版 Wiki 资料库。")
    if vector_dependencies() and all(path.is_file() for path in FILES):
        try:
            return Hybrid()
        except (ImportError, OSError, OperationalError, RuntimeError, AttributeError) as exc:
            # Native libraries may be installed but not loadable on this machine.
            getLogger(__name__).warning("Wiki vector search unavailable (%s), using FTS5", type(exc).__name__)
    return Hybrid(lexical_only=True)


def _lookup(query):
    return _index().lookup(query)


def lookup(query):
    future = _worker.submit(_lookup, query)
    try:
        return future.result(timeout=20)
    finally:
        future.cancel()
