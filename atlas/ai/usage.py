"""Measure provider calls without retaining prompts, responses or credentials."""
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter

_purpose = ContextVar("ai_purpose", default="对话")


@contextmanager
def purpose(label: str):
    """Only use fixed application labels here, never a user-supplied value."""
    token = _purpose.set(label)
    try:
        yield
    finally:
        _purpose.reset(token)


def _model_name(cfg):
    name = cfg.model
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}", name)
            or "//" in name or re.search(r"(^|[/ :])sk-", name, re.I)
            or (cfg.key and cfg.key in name)):
        return "未知模型"
    return name


def _count(*values):
    # Operator-provided endpoints are untrusted. Keep bool, negatives and
    # oversized numbers out of the integer counters. Zero is a real reading.
    return next((n for n in values if type(n) is int and 0 <= n <= 2**31 - 1), None)


@dataclass
class Tokens:
    input: int | None = None
    output: int | None = None
    cached: int | None = None

    def observe(self, usage):
        # Streaming usage is cumulative. The last valid reading of each field
        # wins, even if the provider returns several partial usage packets.
        if not isinstance(usage, dict):
            return
        self.input = _count(usage.get("prompt_tokens"), usage.get("input_tokens"), self.input)
        self.output = _count(usage.get("completion_tokens"), usage.get("output_tokens"), self.output)
        details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details")
        self.cached = _count(
            details.get("cached_tokens") if isinstance(details, dict) else None,
            usage.get("prompt_cache_hit_tokens"), usage.get("cache_read_input_tokens"), self.cached,
        )


@contextmanager
def measure(cfg):
    """One observation per network attempt, including failed and cancelled streams."""
    from atlas.admin.operations import current_monitor

    monitor = current_monitor()
    tokens = Tokens()
    start = perf_counter()
    success = False
    try:
        yield tokens
        success = True
    finally:
        if monitor is not None:
            try:
                monitor.record_ai(
                    model=_model_name(cfg), purpose=_purpose.get(), success=success,
                    elapsed_ms=round((perf_counter() - start) * 1000, 2),
                    input_tokens=tokens.input, output_tokens=tokens.output, cached_tokens=tokens.cached,
                )
            except Exception:
                # A monitoring failure must not lose a reply or trigger a paid retry.
                pass
