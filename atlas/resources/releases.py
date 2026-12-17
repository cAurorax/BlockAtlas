"""Preview a requested release with the same compatibility checks used on install."""
from .providers import ModrinthProvider, resolve_selection


def preview(value, existing, provider=None):
    target, _ = resolve_selection(provider or ModrinthProvider(), value.strip(), existing)
    return target
