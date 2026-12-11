"""Measure warmed Redis and backend timings against a seeded local OpsPulse app.

Run with: docker compose exec -T app python - < scripts/benchmark_cache.py
"""

import asyncio
import json
import math
from statistics import median
from time import perf_counter
from uuid import uuid4

import httpx
import numpy as np

from src.cache.embedding import MODEL_FILE, MODEL_ID, MODEL_REVISION, MiniLM
from src.config import Settings

PASSWORD = "Can you explain the company password reset procedure?"
PARAPHRASE = "Could you explain the company password reset procedure?"
SEED = "What is the company password reset procedure?"
SAMPLES = 20
WARMUPS = 3
FIRST_SEEN_SAMPLES = 5

PAIRS = [
    (PASSWORD, PARAPHRASE, "equivalent"),
    (PASSWORD, SEED, "equivalent"),
    (SEED, "What is the company's password reset procedure?", "equivalent"),
    ("Explain the standard password reset policy.", "Describe the corporate password reset process.", "equivalent"),
    ("Can you explain the staging Kubernetes access procedure?",
     "Could you explain the staging Kubernetes access procedure?", "equivalent"),
    ("Can you explain the corporate VPN configuration procedure?",
     "Could you explain the corporate VPN configuration procedure?", "equivalent"),
    (PASSWORD, "What is the company staging Kubernetes access procedure?", "different intent"),
    (PASSWORD, "What is the status of incident INC-1042?", "tool dependent"),
    (PASSWORD, "Do not explain the company password reset procedure.", "negation"),
]


def stats(values):
    ordered = sorted(values)
    return {
        "median": round(median(ordered), 4),
        "p95_nearest_rank": round(ordered[math.ceil(len(ordered) * .95) - 1], 4),
        "min": round(ordered[0], 4),
        "max": round(ordered[-1], 4),
    }


async def main():
    settings = Settings()
    embedder = MiniLM(settings.embedding_model_dir)
    pairs = []
    for first, second, label in PAIRS:
        a = np.frombuffer(embedder.encode(first), dtype="<f4")
        b = np.frombuffer(embedder.encode(second), dtype="<f4")
        similarity = min(1.0, max(-1.0, float(a @ b)))
        pairs.append({
            "first": first, "second": second, "relationship": label,
            "similarity": round(similarity, 8), "reaches_threshold": similarity >= settings.semantic_cache_threshold,
        })

    observed = {key: [] for key in (
        "minilm_computation_ms", "embedding_request_span_ms", "redis_vector_search_span_ms",
        "backend_chat_execution_ms", "client_http_round_trip_ms",
    )}
    headers = {}
    if settings.app_access_token:
        headers["Authorization"] = f"Bearer {settings.app_access_token.get_secret_value()}"
    payload = {"message": PARAPHRASE, "session_id": f"bench-{uuid4().hex}"}
    first_seen = []
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=10) as client:
        # Confirm a hit before collecting timing, using the exact same live query.
        for iteration in range(WARMUPS + SAMPLES):
            start = perf_counter()
            response = await client.post("/api/chat", json=payload)
            round_trip = (perf_counter() - start) * 1000
            if not response.is_success:
                raise RuntimeError(f"Benchmark HTTP request failed with {response.status_code}")
            result = response.json()
            if result["cache_status"] != "HIT" or result["similarity"] < settings.semantic_cache_threshold:
                raise RuntimeError("Benchmark requires the freshly seeded real demo entry")
            start = perf_counter()
            embedder.encode(PARAPHRASE)
            encode_ms = (perf_counter() - start) * 1000
            if iteration < WARMUPS:
                continue
            if result.get("embedding_memoized") is not True:
                raise RuntimeError("Warm samples require an embedding memo hit")
            spans = {span["name"]: span["duration_ms"] for span in result["spans"]}
            observed["minilm_computation_ms"].append(encode_ms)
            observed["embedding_request_span_ms"].append(spans["Embedding Generation"])
            observed["redis_vector_search_span_ms"].append(spans["Redis Vector Search"])
            observed["backend_chat_execution_ms"].append(result["latency_ms"])
            observed["client_http_round_trip_ms"].append(round_trip)

        # Vary internal spacing per run to force real encoding while preserving tokens and intent.
        nonce = uuid4().bytes
        for index in range(FIRST_SEEN_SAMPLES):
            spacer = " " * (10 + nonce[index]) + "\t" * (1 + index)
            variant = PARAPHRASE.replace("you explain", "you" + spacer + "explain")
            response = await client.post("/api/chat", json={**payload, "message": variant})
            if not response.is_success:
                raise RuntimeError(f"First-seen benchmark request failed with {response.status_code}")
            result = response.json()
            if result["cache_status"] != "HIT" or result["embedding_memoized"] is not False:
                raise RuntimeError("First-seen samples require a real vector computation and Redis hit")
            first_seen.append(result["latency_ms"])

    print(json.dumps({
        "model": MODEL_ID, "model_revision": MODEL_REVISION, "model_artifact": MODEL_FILE,
        "method": "Sequential TTL-valid semantic hits with memoized query vectors, via Compose app loopback HTTP",
        "warmups": WARMUPS, "sample_count": SAMPLES,
        "threshold": settings.semantic_cache_threshold, "cosine_pairs": pairs,
        "latencies_ms": {key: stats(values) for key, values in observed.items()},
        "first_seen_vector_backend_ms": stats(first_seen),
        "first_seen_vector_samples_ms": [round(value, 5) for value in first_seen],
        "targets": {
            "redis_p95_below_20ms": stats(observed["redis_vector_search_span_ms"])["p95_nearest_rank"] < 20,
            "backend_p95_below_25ms": stats(observed["backend_chat_execution_ms"])["p95_nearest_rank"] < 25,
        },
        "samples_ms": {key: [round(value, 5) for value in values] for key, values in observed.items()},
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
