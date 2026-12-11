"""Verify production with a bounded live smoke test and semantic cache timings."""

import argparse
import json
import math
import re
import statistics
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from src.agent.policy import redact
from src.config import Settings

SEED = "Can you explain the company password reset procedure?"
PARAPHRASE = "Could you explain the company password reset procedure?"
INCIDENT = "Use the incident_status tool to check incident INC-1042."
TOKEN_FILE = Path(".opspulse/railway-access-token")


def distribution(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "samples": len(ordered),
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 3),
        "max_ms": round(ordered[-1], 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="HTTPS origin of the OpsPulse Railway service")
    parser.add_argument("--live", action="store_true", help="Run the bounded paid generation scenarios")
    args = parser.parse_args()
    origin = urlsplit(args.url)
    if (
        origin.scheme != "https" or not origin.hostname or not origin.hostname.endswith(".up.railway.app")
        or origin.username or origin.password or origin.port not in (443, None)
        or origin.path not in ("", "/") or origin.query or origin.fragment
    ):
        raise SystemExit("Expected a Railway-generated HTTPS origin")

    settings = Settings()
    auth_token = TOKEN_FILE.read_text().strip()
    headers = {"Authorization": f"Bearer {auth_token}"}
    secrets = tuple(secret.get_secret_value() for secret in (
        settings.openai_api_key, settings.langfuse_public_key, settings.langfuse_secret_key,
    ) if secret) + (auth_token,)
    session = f"railway-qa-{uuid4().hex}"
    scenarios = []
    link_project = None

    with httpx.Client(base_url=args.url, timeout=35, follow_redirects=False) as client:
        health = client.get("/health")
        home = client.get("/")
        unauthorized_chat = client.post("/api/chat", json={"message": PARAPHRASE, "session_id": session})
        unauthorized_metrics = client.get("/metrics")
        if not (
            health.status_code == 200 and health.json()["redis"] and health.json()["vector_index"]
            and health.json()["embedding"] and health.json()["generation_configured"]
            and health.json()["trace_project_resolved"] and home.status_code == 200
            and "OpsPulse" in home.text and "frame-ancestors 'none'" in home.headers.get("content-security-policy", "")
            and unauthorized_chat.status_code == 401 and unauthorized_metrics.status_code == 401
        ):
            raise RuntimeError("Health, cockpit or unauthenticated access check failed")
        if not args.live:
            print(json.dumps({"health": health.json(), "cockpit_http": home.status_code,
                              "blocked_unauthenticated_requests": 2}))
            return

        def send(label: str, message: str, refresh: bool = False) -> dict:
            nonlocal link_project
            started = time.perf_counter()
            response = client.post("/api/chat", headers=headers, json={
                "message": message, "session_id": session, "force_refresh": refresh,
            })
            envelope_ms = (time.perf_counter() - started) * 1_000
            if response.status_code != 200:
                raise RuntimeError(f"{label} returned HTTP {response.status_code}")
            payload = response.json()
            if not payload.get("response") or not payload.get("trace_url"):
                raise RuntimeError("The API omitted an answer or trace link")
            link = urlsplit(payload["trace_url"])
            match = re.fullmatch(r"/project/([^/]+)/traces/([0-9a-f]{32})", link.path)
            if (not match or link.query or link.fragment or match[2] != payload["trace_id"]
                    or f"{link.scheme}://{link.netloc}" != settings.langfuse_url):
                raise RuntimeError("The trace link did not match the configured region and trace ID")
            if link_project is None:
                link_project = match[1]
            if link_project != match[1]:
                raise RuntimeError("Trace links used inconsistent projects")
            result = {
                "scenario": label, "https_round_trip_ms": round(envelope_ms, 3),
                **{key: payload[key] for key in (
                    "cache_status", "bypass_reason", "similarity", "latency_ms", "embedding_memoized",
                    "model", "prompt_tokens", "completion_tokens", "estimated_generation_cost_usd", "tokens_saved",
                    "estimated_cost_saved_usd", "trace_id", "tool_calls", "spans",
                )},
                "trace_url": redact(payload["trace_url"], secrets),
            }
            print(json.dumps(result), flush=True)
            return payload | {"https_round_trip_ms": envelope_ms}

        if args.live:
            miss = send("cold MISS", SEED)
            if (miss["cache_status"] != "MISS" or not EmbeddingMeasurement(miss).has_span("Cache Update")
                    or not miss["prompt_tokens"] or not miss["completion_tokens"]
                    or not miss["estimated_generation_cost_usd"]):
                raise RuntimeError("The initial query did not produce a cold seeded miss")
            hit = send("semantic paraphrase", PARAPHRASE)
            if (hit["cache_status"] != "HIT" or hit["similarity"] < 0.95 or hit["prompt_tokens"] != 0
                    or hit["tokens_saved"] != miss["prompt_tokens"] + miss["completion_tokens"]):
                raise RuntimeError("The paraphrase did not reuse the generated answer")
            forced = send("forced refresh", PARAPHRASE, True)
            if (forced["cache_status"] != "BYPASS" or forced["bypass_reason"] != "force_refresh"
                    or not forced["completion_tokens"]):
                raise RuntimeError("Force Cache Bypass did not generate a new answer")
            tool = send("simulated incident", INCIDENT)
            if (tool["cache_status"] != "BYPASS" or tool["tool_calls"] != 1
                    or not tool["response"].startswith("Simulated enterprise system")
                    or [span["name"] for span in tool["spans"]].count("LLM Generation") != 2
                    or not EmbeddingMeasurement(tool).has_span("Tool Execution")):
                raise RuntimeError("The simulated incident did not execute the expected tool loop")
            scenarios.extend([miss["trace_id"], hit["trace_id"], forced["trace_id"], tool["trace_id"]])

        warm_samples = []
        for i in range(10):
            result = send(f"warm hit {i + 1}", PARAPHRASE)
            if result["cache_status"] != "HIT" or result["embedding_memoized"] is not True:
                raise RuntimeError("Warm measurements require a previously seeded semantic result")
            warm_samples.append(result)
        fresh_samples = []
        for i in range(4):
            spacing = "".join("\t" if bit == "1" else " " for bit in f"{uuid4().int:0128b}")
            probe = PARAPHRASE.replace("you explain", f"you{spacing}explain")
            result = send(f"first-seen vector {i + 1}", probe)
            if result["cache_status"] != "HIT" or result["embedding_memoized"] is not False:
                raise RuntimeError("Fresh measurements require encoding a previously unseen string")
            fresh_samples.append(result)
        metrics = client.get("/metrics", headers=headers)
        if metrics.status_code != 200:
            raise RuntimeError("Authenticated metrics were unavailable")

    print(json.dumps({
        "summary": {
            "origin": args.url, "health": health.json(), "blocked_unauthenticated_requests": 2,
            "live_trace_ids": scenarios, "authenticated_metrics": metrics.json(),
            "warm_backend": distribution([result["latency_ms"] for result in warm_samples]),
            "warm_redis": distribution([EmbeddingMeasurement(result).duration("Redis Vector Search")
                                        for result in warm_samples]),
            "warm_https_round_trip": distribution([result["https_round_trip_ms"] for result in warm_samples]),
            "first_seen_embedding": distribution([EmbeddingMeasurement(result).duration("Embedding Generation")
                                                   for result in fresh_samples]),
            "first_seen_backend": distribution([result["latency_ms"] for result in fresh_samples]),
            "first_seen_https_round_trip": distribution([result["https_round_trip_ms"] for result in fresh_samples]),
        }
    }), flush=True)


class EmbeddingMeasurement:
    def __init__(self, result: dict):
        self.spans = {span["name"]: span for span in result["spans"]}

    def has_span(self, name: str) -> bool:
        return name in self.spans and self.spans[name]["status"] == "ok"

    def duration(self, name: str) -> float:
        if not self.has_span(name):
            raise RuntimeError(f"Successful {name} span missing")
        return self.spans[name]["duration_ms"]


if __name__ == "__main__":
    try:
        main()
    except (httpx.HTTPError, OSError, RuntimeError) as failure:
        raise SystemExit(str(failure) if isinstance(failure, RuntimeError) else type(failure).__name__) from None
