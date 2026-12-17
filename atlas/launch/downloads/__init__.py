"""Pinned game installation. The caller publishes only after the final cancellation check."""

from .installer import download_runtime

__all__ = ["download_runtime"]
