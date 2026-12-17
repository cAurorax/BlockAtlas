"""Retry malformed model responses once without exposing the raw payload."""

from fastapi import HTTPException


class ModelResultError(ValueError):
    """A validation failure with a player-safe explanation after retry."""


def checked_json(
    call,
    parse,
    *,
    on_timeout=None,
    error="模型回复格式有误或调用了当前不可用的工具，草稿未修改。请检查联网开关，或一次只提一个要求。",
):
    for attempt in range(2):
        try:
            raw = call(attempt)
        except HTTPException as exc:
            # Only explicitly opted-in read-only calls may retry a timeout.
            # This shares the existing retry slot with invalid JSON.
            if attempt or exc.status_code != 504 or on_timeout is None:
                raise
            on_timeout()
            continue
        try:
            return parse(raw)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            if attempt:
                raise HTTPException(502, str(exc) if isinstance(exc, ModelResultError) else error) from None
