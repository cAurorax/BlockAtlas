"""Exercise monitoring screens with isolated counters and a paused test download."""
from backend.auth.security import now
from tests.support.browser import run_browser


def prepare(app):
    app.state.launch_tasks.journal(2, "install").record(dict(status="paused", started_at=now(), percent=53))
    metrics = app.state.operations
    metrics.record_ai(model="local-demo", purpose="对话", success=True, elapsed_ms=120,
                      input_tokens=2100, output_tokens=151, cached_tokens=0)
    metrics.record_ai(model="local-demo", purpose="对话", success=False, elapsed_ms=40)
    metrics.record_ai(model="demo-vision", purpose="图片识别", success=True, elapsed_ms=300)


if __name__ == "__main__":
    run_browser("admin/operations.cjs", prepare=prepare)
