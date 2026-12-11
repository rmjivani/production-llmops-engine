"""Check Langfuse OTLP delivery for a real cached request without an OpenAI call.

Run after seeding the demo cache:
docker compose exec -T app python - < scripts/verify_langfuse_delivery.py
"""

import asyncio
import base64
import json
from uuid import uuid4

import requests
from langfuse import Langfuse
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from redis.asyncio import Redis

from src.agent.backend import Backend, namespace
from src.agent.policy import redact
from src.cache.embedding import MiniLM
from src.cache.semantic_cache import SemanticCache
from src.config import Settings
from src.telemetry.tracing import Telemetry


async def main():
    settings = Settings()
    public_key = settings.langfuse_public_key.get_secret_value()
    secret_key = settings.langfuse_secret_key.get_secret_value()
    auth = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()
    responses = []
    session = requests.Session()

    def record(response, *args, **kwargs):
        rejected = 0
        if response.ok:
            if "json" in response.headers.get("content-type", ""):
                report = response.json()
                partial = report.get("partialSuccess", report.get("partial_success", {}))
                rejected = int(partial.get("rejectedSpans", partial.get("rejected_spans", 0)))
            elif response.content:
                reply = ExportTraceServiceResponse.FromString(response.content)
                rejected = reply.partial_success.rejected_spans
        responses.append((response.status_code, rejected))

    session.hooks["response"].append(record)
    exporter = OTLPSpanExporter(
        endpoint=f"{settings.langfuse_url}/api/public/otel/v1/traces",
        headers={"Authorization": f"Basic {auth}", "x-langfuse-ingestion-version": "4"},
        session=session, timeout=5,
    )
    probe_settings = settings.model_copy(update={
        "openai_api_key": None, "langfuse_tracing_enabled": False,
    })
    telemetry = Telemetry(probe_settings)
    telemetry.client = Langfuse(
        public_key=public_key, secret_key=secret_key, base_url=settings.langfuse_url,
        tracer_provider=telemetry.provider, span_exporter=exporter, timeout=5, flush_at=500,
    )
    redis = Redis.from_url(settings.redis_url.get_secret_value(), protocol=2)
    try:
        await telemetry.resolve_project()
        backend = Backend(
            probe_settings, SemanticCache(redis, namespace(settings), settings.semantic_cache_threshold),
            telemetry, MiniLM(settings.embedding_model_dir),
        )
        result = await backend.chat(
            "Could you explain the company password reset procedure?", f"delivery-{uuid4().hex}",
        )
        if result["cache_status"] != "HIT" or not result["trace_url"]:
            raise RuntimeError("Verification requires a seeded cache entry and a resolved Langfuse project")
        await telemetry.flush()
        print(json.dumps({
            "trace_id": result["trace_id"],
            "trace_url": redact(result["trace_url"], (public_key, secret_key)),
            "observation_names": [span["name"] for span in result["spans"]],
            "cache_status": result["cache_status"], "similarity": result["similarity"],
            "otlp_responses": [{"http_status": status, "rejected_spans": rejected}
                               for status, rejected in responses],
        }, indent=2))
        if not responses or any(status != 200 or rejected for status, rejected in responses):
            raise RuntimeError("Langfuse ingestion did not confirm full OTLP delivery")
    finally:
        await redis.aclose()
        await telemetry.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        raise SystemExit(f"Langfuse delivery check failed ({type(error).__name__})") from None
