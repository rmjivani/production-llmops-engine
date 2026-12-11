import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from langfuse import Langfuse
from openai.types.chat import ChatCompletion
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.agent.backend import Backend, Usage
from src.config import Settings
from src.telemetry.tracing import RequestTrace, Telemetry


def test_usage_cost_distinguishes_uncached_input_cached_input_and_output():
    usage = Usage(1100, 100, 1000) + Usage(20, 5, 0)
    assert usage == Usage(1120, 105, 1000)
    assert usage.costs((0.4, 0.1, 1.6)) == pytest.approx({
        "input": 0.000148, "output": 0.000168, "total": 0.000316,
    })


def test_base_url_takes_precedence_and_host_is_supported():
    return_settings = {"_env_file": None, "langfuse_host": "https://region-a.example.invalid/"}
    assert Settings(**return_settings).langfuse_url == "https://region-a.example.invalid"
    assert Settings(**return_settings, langfuse_base_url="https://region-b.example.invalid").langfuse_url.endswith(
        "region-b.example.invalid"
    )


async def test_trace_link_delegates_to_sdk_and_works_with_plural_path():
    telemetry = Telemetry(Settings(_env_file=None, langfuse_tracing_enabled=False))
    client = Mock()
    client.get_trace_url.side_effect = lambda trace_id: (
        "https://region.example.invalid/project/fixture-project/traces/" + trace_id
    )
    telemetry.client = client
    identifier = "1" * 32  # Fixture ID only. No request or link was sent to Cloud.
    assert telemetry.trace_url(identifier) is None
    await telemetry.resolve_project()
    assert telemetry.trace_url(identifier) == client.get_trace_url(trace_id=identifier)
    await telemetry.close()


async def test_otel_context_propagates_to_thread_and_resets():
    telemetry = Telemetry(Settings(_env_file=None, langfuse_tracing_enabled=False))
    request = RequestTrace(telemetry)
    with request.span("Agent Request"):
        with request.span("Semantic Cache Lookup"):
            span_id = await asyncio.to_thread(lambda: trace.get_current_span().get_span_context().span_id)
    root, child = request.spans
    assert child.span_id == f"{span_id:016x}"
    assert child.parent_span_id == root.span_id
    assert root.duration_ms >= child.duration_ms > 0
    assert not trace.get_current_span().get_span_context().is_valid
    await telemetry.close()


def _completion(content, tool_call=None):
    message = {"role": "assistant", "content": content}
    if tool_call:
        message["tool_calls"] = [tool_call]
    return ChatCompletion.model_validate({
        "id": "fixture-only", "object": "chat.completion", "created": 1,
        "model": "gpt-4.1-mini-2025-04-14",
        "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if tool_call else "stop"}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
    })


async def test_tool_loop_records_sdk_root_children_usage_and_sanitization():
    settings = Settings(_env_file=None, langfuse_tracing_enabled=False)
    exporter = InMemorySpanExporter()
    telemetry = Telemetry(settings)
    # Real SDK observations and OpenTelemetry export, in memory. The provider replies are fixtures.
    telemetry.client = Langfuse(
        public_key=f"pk-lf-unit-{uuid4().hex}", secret_key="unit-only",
        base_url="https://unreachable.example.invalid", span_exporter=exporter,
        tracer_provider=telemetry.provider, flush_at=100,
    )
    backend = Backend(settings, SimpleNamespace(redis=AsyncMock()), telemetry, None)
    call = {
        "id": "fixture-call", "type": "function",
        "function": {"name": "incident_status", "arguments": '{"incident_id":"INC-1042"}'},
    }
    complete = AsyncMock(side_effect=[
        _completion(None, call),
        _completion("The incident is investigating."),
    ])
    backend.openai = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
    try:
        run = await backend.chat("Check INC-1042 for user@example.invalid", "unit-session")
        assert run["prompt_tokens"] == 40
        assert run["completion_tokens"] == 20
        assert run["estimated_generation_cost_usd"] == pytest.approx(0.000048)
        assert run["tool_calls"] == 1
        assert run["response"].startswith("Simulated enterprise system\n\n")
        assert "user@example.invalid" not in str(complete.call_args_list)
        await telemetry.flush()
        spans = exporter.get_finished_spans()
        root = next(span for span in spans if span.name == "Agent Request")
        children = [span for span in spans if span.name != "Agent Request"]
        assert len(children) == 4
        assert root.parent is None
        assert all(span.parent.span_id == root.context.span_id
                   and span.context.trace_id == root.context.trace_id
                   and span.end_time > span.start_time for span in children)
        llm = [span for span in children if span.name == "LLM Generation"]
        assert len(llm) == 2
        for span in llm:
            usage = json.loads(span.attributes["langfuse.observation.usage_details"])
            assert usage["input"] == 20 and usage["output"] == 10
            assert json.loads(span.attributes["langfuse.observation.cost_details"])["total"] > 0
        assert "user@example.invalid" not in str([span.attributes for span in spans])
        assert all(span["duration_ms"] > 0 for span in run["spans"])
    finally:
        await telemetry.close()


@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, b"", 0),
    (200, b'{"partialSuccess":{"rejectedSpans":2}}', 2),
    (200, b'invalid-json', None),
    (403, b'{"error":"permission denied"}', None),
])
def test_otlp_receipt_does_not_confuse_rejection_or_invalid_body_with_success(status, body, expected):
    from requests import Response

    from src.telemetry.delivery import rejected_spans

    response = Response()
    response.status_code = status
    response.headers["Content-Type"] = "application/json"
    response._content = body
    assert rejected_spans(response) == expected
