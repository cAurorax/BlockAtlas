"""Search the internal workshop guide without loading assistant services."""

from .indexer import GUIDE_PATH, index, lookup

__all__ = ["GUIDE_PATH", "index", "lookup"]
