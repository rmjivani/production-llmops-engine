import asyncio
import hashlib
import logging
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from time import perf_counter_ns

from langfuse import Langfuse, propagate_attributes
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from src.config import Settings
from src.telemetry.delivery import ReceiptExporter


@dataclass
class SpanTiming:
    name: str
    span_id: str
    parent_span_id: str | None
    start_ms: float
    duration_ms: float = 0
    status: str = "ok"


def _span_id(context: trace.SpanContext) -> str | None:
    return f"{context.span_id:016x}" if context.is_valid else None


class Observation:
    def __init__(self, timing: SpanTiming, sdk_observation):
        self.timing = timing
        self.sdk_observation = sdk_observation

    def update(self, **fields) -> None:
        if self.sdk_observation is not None:
            self.sdk_observation.update(**fields)

    def error(self, reason: str) -> None:
        self.timing.status = "error"
        trace.get_current_span().set_status(trace.StatusCode.ERROR, reason)
        self.update(level="ERROR", status_message=reason)


class RequestTrace:
    def __init__(self, telemetry: "Telemetry"):
        self.telemetry = telemetry
        self.started_ns = perf_counter_ns()
        self.spans: list[SpanTiming] = []
        self.trace_id: str | None = None

    def elapsed_ms(self) -> float:
        return (perf_counter_ns() - self.started_ns) / 1_000_000

    @contextmanager
    def span(self, name: str, observation_type: str = "span", **fields):
        parent = _span_id(trace.get_current_span().get_span_context())
        start = self.elapsed_ms()
        with ExitStack() as stack:
            if self.telemetry.client is not None:
                sdk = stack.enter_context(self.telemetry.client.start_as_current_observation(
                    name=name, as_type=observation_type, **fields
                ))
            else:
                stack.enter_context(self.telemetry.local.start_as_current_span(
                    name, record_exception=False, set_status_on_exception=False
                ))
                sdk = None
            context = trace.get_current_span().get_span_context()
            self.trace_id = f"{context.trace_id:032x}"
            timing = SpanTiming(name, _span_id(context), parent, start)
            self.spans.append(timing)
            observation = Observation(timing, sdk)
            try:
                yield observation
            except BaseException:
                observation.error("operation did not complete")
                # Close the SDK context without attaching exception bodies or stack traces.
                stack.close()
                raise
            finally:
                timing.duration_ms = self.elapsed_ms() - start


class Telemetry:
    def __init__(self, settings: Settings):
        self.provider = TracerProvider()
        self.local = self.provider.get_tracer("opspulse")
        self.client = None
        self.project_resolved = False
        for name in ("langfuse", "opentelemetry", "httpx", "httpcore", "openai"):
            logging.getLogger(name).setLevel(logging.CRITICAL)
        if settings.langfuse_tracing_enabled and settings.langfuse_public_key and settings.langfuse_secret_key:
            public_key = settings.langfuse_public_key.get_secret_value()
            secret_key = settings.langfuse_secret_key.get_secret_value()
            exporter = ReceiptExporter(settings.langfuse_url, public_key, secret_key) if settings.log_otlp_receipts else None
            self.client = Langfuse(
                public_key=public_key,
                secret_key=secret_key,
                base_url=settings.langfuse_url,
                tracer_provider=self.provider,
                timeout=3,
                sample_rate=1.0,
                span_exporter=exporter,
            )

    async def resolve_project(self) -> None:
        if self.client is None:
            return
        try:
            # Prime the SDK's project-ID cache so chat requests never resolve it over HTTP.
            url = await asyncio.to_thread(self.client.get_trace_url, trace_id="0" * 32)
            self.project_resolved = bool(url)
        except Exception:
            logging.getLogger("opspulse").warning("Langfuse project lookup unavailable")

    def trace_url(self, trace_id: str | None) -> str | None:
        if self.project_resolved and trace_id:
            return self.client.get_trace_url(trace_id=trace_id)
        return None

    def attributes(self, session_id: str):
        # Pseudonymous and stable for a caller session. Nothing is forwarded as HTTP baggage.
        session_hash = hashlib.sha256(session_id.encode()).hexdigest()
        if self.client is None:
            return nullcontext()
        return propagate_attributes(session_id=session_hash, trace_name="Agent Request")

    async def flush(self) -> None:
        if self.client is not None:
            await asyncio.to_thread(self.client.flush)

    async def close(self) -> None:
        if self.client is not None:
            await asyncio.to_thread(self.client.shutdown)
        else:
            self.provider.shutdown()
