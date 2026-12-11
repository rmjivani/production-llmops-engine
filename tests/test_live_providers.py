"""Explicitly opt in with OPSPULSE_RUN_LIVE=1 and a cold local app cache."""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import uuid4

import httpx
import pytest

from src.agent.policy import redact
from src.config import Settings
from src.telemetry.tracing import RequestTrace, Telemetry
from tests.conftest import PARAPHRASE, PASSWORD


@pytest.mark.live
async def test_live_openai_redis_stack_and_langfuse_cloud():
    if os.getenv("OPSPULSE_RUN_LIVE") != "1":
        pytest.skip("explicit opt-in for paid generation")
    settings = Settings()
    assert settings.openai_api_key and settings.langfuse_public_key and settings.langfuse_secret_key
    evidence_secrets = (
        settings.openai_api_key.get_secret_value(),
        settings.langfuse_public_key.get_secret_value(),
        settings.langfuse_secret_key.get_secret_value(),
    )
    telemetry = Telemetry(settings)
    assert telemetry.client is not None
    session = f"qa-live-{uuid4().hex}"
    headers = {}
    if settings.app_access_token:
        headers["Authorization"] = f"Bearer {settings.app_access_token.get_secret_value()}"
    url = httpx.URL(os.getenv("OPSPULSE_LIVE_URL", "http://127.0.0.1:8020"))
    assert url.scheme == "http" and url.host in {"localhost", "127.0.0.1", "::1"}
    try:
        async with httpx.AsyncClient(base_url=url, headers=headers, timeout=35) as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json()["trace_project_resolved"], "Langfuse project must resolve before paid calls"

            async def send(label, message, force_refresh=False):
                response = await client.post("/api/chat", json={
                    "message": message, "session_id": session, "force_refresh": force_refresh,
                })
                assert response.status_code == 200, f"{label} returned HTTP {response.status_code}"
                result = response.json()
                print(json.dumps({
                    "check": label,
                    **{field: result[field] for field in (
                        "cache_status", "similarity", "embedding_memoized", "latency_ms", "model", "prompt_tokens",
                        "completion_tokens", "estimated_generation_cost_usd", "tokens_saved",
                        "estimated_cost_saved_usd", "trace_id", "tool_calls", "spans",
                    )},
                    "trace_url": redact(result["trace_url"], evidence_secrets) if result["trace_url"] else None,
                }), flush=True)
                assert result["response"]
                return result

            miss = await send("cold policy miss", PASSWORD)
            assert miss["cache_status"] == "MISS", "start with a cold cache namespace"
            assert miss["prompt_tokens"] > 0 and miss["completion_tokens"] > 0
            assert miss["estimated_generation_cost_usd"] > 0
            assert any(span["name"] == "Cache Update" and span["status"] == "ok" for span in miss["spans"])
            hit = await send("semantic policy hit", PARAPHRASE)
            assert hit["cache_status"] == "HIT" and hit["similarity"] >= 0.95
            assert hit["response"] == miss["response"]
            assert hit["tokens_saved"] == miss["prompt_tokens"] + miss["completion_tokens"]
            assert hit["prompt_tokens"] == hit["completion_tokens"] == 0
            bypass = await send("forced fresh generation", PARAPHRASE, True)
            assert bypass["cache_status"] == "BYPASS" and bypass["bypass_reason"] == "force_refresh"
            assert bypass["prompt_tokens"] > 0 and bypass["completion_tokens"] > 0
            tool = await send("incidents function call", "Use the incident_status tool to check incident INC-1042.")
            assert tool["cache_status"] == "BYPASS" and tool["tool_calls"] == 1
            assert "simulat" in tool["response"].lower()
            assert sum(span["name"] == "LLM Generation" for span in tool["spans"]) == 2

        probe = RequestTrace(telemetry)
        with probe.span("OpsPulse Export Verification"):
            with telemetry.attributes(session):
                with probe.span("Explicit Flush Check"):
                    pass
        await telemetry.flush()
        await telemetry.resolve_project()
        assert telemetry.project_resolved
        expected = {
            item["trace_id"]: {span["span_id"]: span for span in item["spans"]}
            for item in (miss, hit, bypass, tool)
        }
        expected[probe.trace_id] = {span.span_id: vars(span) for span in probe.spans}
        for item in (miss, hit, bypass, tool):
            if item["trace_url"] != telemetry.trace_url(item["trace_id"]):
                pytest.fail("The response trace URL did not match the SDK URL", pytrace=False)

        def find(trace_id):
            return telemetry.client.api.observations.get_many(
                fields="core,basic,usage,model",
                trace_id=trace_id, from_start_time=datetime.now(UTC) - timedelta(minutes=10), limit=50,
            ).data

        deadline = monotonic() + 100
        pending = set(expected)
        while pending and monotonic() < deadline:
            batch = sorted(pending)
            replies = await asyncio.gather(*(asyncio.to_thread(find, identifier) for identifier in batch))
            for identifier, observations in zip(batch, replies, strict=True):
                seen = {observation.id: observation for observation in observations}
                if not expected[identifier].keys() <= seen.keys():
                    continue
                for span_id, measurement in expected[identifier].items():
                    observation = seen[span_id]
                    assert observation.trace_id == identifier and observation.name == measurement["name"]
                    assert observation.parent_observation_id == measurement["parent_span_id"]
                    assert observation.end_time > observation.start_time
                    assert observation.session_id and observation.session_id != session
                    if observation.name == "LLM Generation":
                        assert observation.model and observation.usage_details["total"] > 0
                        assert observation.cost_details["total"] > 0
                pending.remove(identifier)
                trace_url = telemetry.trace_url(identifier)
                print(json.dumps({"langfuse_cloud": "verified", "trace_id": identifier,
                                  "observations": len(observations), "url": redact(trace_url, evidence_secrets)}),
                      flush=True)
            if pending:
                await asyncio.sleep(3)
        assert not pending, f"Cloud observation polling timed out for {len(pending)} trace(s)"
    finally:
        await telemetry.close()
