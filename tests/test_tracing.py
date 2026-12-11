from src.config import Settings
from src.telemetry.tracing import RequestTrace, Telemetry


def test_local_trace_has_parent():
    trace = RequestTrace(Telemetry(Settings(_env_file=None, langfuse_tracing_enabled=False)))
    with trace.span("Agent Request"):
        with trace.span("Semantic Cache Lookup"):
            pass
    root, child = trace.spans
    assert child.parent_span_id == root.span_id
    assert child.duration_ms > 0
