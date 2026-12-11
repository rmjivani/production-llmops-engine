import base64
import json
import logging

from google.protobuf.message import DecodeError
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from requests import Response, Session


def rejected_spans(response: Response) -> int | None:
    """Read a successful OTLP response without retaining its body."""
    if response.status_code != 200:
        return None
    if not response.content:
        return 0
    try:
        if "json" in response.headers.get("content-type", ""):
            report = response.json()
            partial = report.get("partialSuccess", report.get("partial_success", {}))
            return int(partial.get("rejectedSpans", partial.get("rejected_spans", 0)))
        reply = ExportTraceServiceResponse.FromString(response.content)
        return reply.partial_success.rejected_spans
    except (AttributeError, DecodeError, TypeError, ValueError):
        return None


class ReceiptExporter(OTLPSpanExporter):
    """Log transport acknowledgements without credentials, payloads or project identifiers."""

    def __init__(self, origin: str, public_key: str, secret_key: str):
        self.http_status = None
        self.rejected_count = None
        session = Session()
        session.hooks["response"].append(self._record)
        auth = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode("ascii")
        super().__init__(
            endpoint=f"{origin}/api/public/otel/v1/traces",
            headers={"Authorization": f"Basic {auth}", "x-langfuse-ingestion-version": "4"},
            timeout=5, session=session,
        )

    def _record(self, response: Response, *args, **kwargs) -> None:
        self.http_status = response.status_code
        self.rejected_count = rejected_spans(response)

    def export(self, spans):
        self.http_status = None
        self.rejected_count = None
        result = super().export(spans)
        trace_ids = {f"{span.context.trace_id:032x}" for span in spans if span.context is not None}
        logging.getLogger("uvicorn.error").info("OpsPulse OTLP receipt %s", json.dumps({
            "http_status": self.http_status,
            "rejected_spans": self.rejected_count,
            "trace_ids": sorted(trace_ids),
            "span_count": len(spans),
        }, separators=(",", ":")))
        return result
