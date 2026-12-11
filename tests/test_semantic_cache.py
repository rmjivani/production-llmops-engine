import asyncio
import json
import math
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError, ResponseError

from src.agent.backend import Backend, Generation, Usage, namespace
from src.agent.budget import Budget
from src.agent.policy import cache_intent
from src.cache.semantic_cache import CacheEntry, SearchResult, SemanticCache, similarity_from_distance
from src.config import Settings
from src.telemetry.tracing import Telemetry
from tests.conftest import PARAPHRASE, PASSWORD, UNRELATED

ENTRY = CacheEntry(PASSWORD, "A synthetic policy answer.", "gpt-4.1-mini-2025-04-14", 200, 40, 400, 0.01)
PASSWORD_INTENT = "password_reset"


@pytest.mark.parametrize(("distance", "expected"), [(0, 1), (0.05, 0.95), (0.4, 0.6), (2, -1)])
def test_cosine_distance_conversion(distance, expected):
    assert similarity_from_distance(distance) == pytest.approx(expected)


@pytest.mark.parametrize("distance", [math.nan, math.inf, -0.1, 2.1])
def test_invalid_distances_are_rejected(distance):
    with pytest.raises(ValueError):
        similarity_from_distance(distance)


@pytest.mark.parametrize(("distance", "accepted"), [(0.05, True), (0.0500000001, False)])
async def test_threshold_boundary(distance, accepted):
    redis = AsyncMock()
    cache = SemanticCache(redis, "unit", 0.95)
    cache.ready = True
    # Mock Redis wire response to exercise the precisely representable acceptance boundary.
    redis.execute_command.return_value = [
        1, b"key", [b"distance", str(distance).encode(), b"entry", json.dumps(asdict(ENTRY)).encode()]
    ]
    result = await cache.search(PASSWORD_INTENT, b"test")
    assert (result.entry is not None) is accepted


def test_namespace_changes_with_model_policy_and_pricing(monkeypatch):
    settings = Settings(_env_file=None)
    original = namespace(settings)
    assert namespace(settings.model_copy(update={"openai_model": "different-model"})) != original
    repriced = Settings(
        _env_file=None, openai_input_usd_per_million=0.4,
        openai_cached_input_usd_per_million=0.1, openai_output_usd_per_million=2,
    )
    assert namespace(repriced) != original
    monkeypatch.setattr("src.agent.backend.POLICY_VERSION", "new")
    assert namespace(settings) != original


@pytest.fixture
async def fake_backend():
    settings = Settings(_env_file=None, langfuse_tracing_enabled=False)
    telemetry = Telemetry(settings)
    cache = SimpleNamespace(redis=AsyncMock(), search=AsyncMock(), store=AsyncMock())
    backend = Backend(settings, cache, telemetry, SimpleNamespace(encode=Mock(return_value=b"test-vector")))
    backend.generate = AsyncMock(return_value=Generation(
        "Fresh answer", settings.generation_model, Usage(22, 17), 0.001, 0, True
    ))
    yield backend
    await telemetry.close()


@pytest.mark.parametrize("query", [
    "What is the password reset procedure today?",
    "What is my password reset procedure?",
    "What is the password reset procedure for test@example.invalid?",
    "What is the password reset procedure? Check whether VPN is down.",
    "Do not explain the company password reset procedure.",
    "What is the equivalent procedure for a production Kubernetes cluster?",
])
async def test_unsafe_eligibility_prevents_reads_and_writes(fake_backend, query):
    result = await fake_backend.chat(query, "session")
    assert result["cache_status"] == "BYPASS"
    fake_backend.cache.search.assert_not_awaited()
    fake_backend.cache.store.assert_not_awaited()
    fake_backend.embedder.encode.assert_not_called()


async def test_force_refresh_bypasses_a_primed_cache(fake_backend):
    fake_backend.cache.search.return_value = SearchResult(ENTRY, 1)
    hit = await fake_backend.chat(PASSWORD, "session")
    result = await fake_backend.chat(PASSWORD, "session", force_refresh=True)
    assert hit["response"] == ENTRY.response
    assert result["cache_status"] == "BYPASS"
    assert result["response"] != hit["response"]
    assert result["prompt_tokens"] == 22
    fake_backend.generate.assert_awaited_once()
    fake_backend.cache.search.assert_awaited_once()
    fake_backend.cache.store.assert_not_awaited()


async def test_memoized_query_vectors_still_query_redis(fake_backend):
    fake_backend.cache.search.return_value = SearchResult(ENTRY, 1)
    first = await fake_backend.chat(PASSWORD, "session")
    cached = await fake_backend.chat(PASSWORD, "session")
    assert first["embedding_memoized"] is False
    assert cached["embedding_memoized"] is True
    fake_backend.embedder.encode.assert_called_once_with(PASSWORD)
    assert fake_backend.cache.search.await_count == 2


async def test_defense_in_depth_blocks_tool_dependent_response(fake_backend):
    fake_backend.cache.search.return_value = SearchResult()
    fake_backend.generate.return_value = Generation(
        "Simulated fixture", fake_backend.settings.generation_model, Usage(22, 17), 0, 1, True
    )
    result = await fake_backend.chat(PASSWORD, "session")
    assert result["tool_calls"] == 1
    fake_backend.cache.store.assert_not_awaited()


async def test_redis_failure_generates_without_storing(fake_backend):
    fake_backend.cache.search.side_effect = ConnectionError("private endpoint")
    result = await fake_backend.chat(PASSWORD, "session")
    assert result["cache_status"] == "BYPASS"
    assert result["bypass_reason"] == "cache_unavailable"
    assert result["response"] == "Fresh answer"
    assert "private endpoint" not in str(result)
    assert any(span["name"] == "Redis Vector Search" and span["status"] == "error"
               for span in result["spans"])
    fake_backend.cache.store.assert_not_awaited()


async def test_redis_cache_write_failure_preserves_response(fake_backend):
    fake_backend.cache.search.return_value = SearchResult()
    fake_backend.cache.store.side_effect = ConnectionError
    result = await fake_backend.chat(PASSWORD, "session")
    assert result["cache_status"] == "MISS"
    assert result["response"] == "Fresh answer"
    assert result["spans"][-1]["name"] == "Cache Update"
    assert result["spans"][-1]["status"] == "error"


@pytest.mark.integration
async def test_real_exact_match_and_ttl(real_cache, minilm):
    vector = minilm.encode(PASSWORD)
    key = await real_cache.store(PASSWORD_INTENT, vector, ENTRY)
    result = await real_cache.search(PASSWORD_INTENT, vector)
    assert result.similarity > 0.99
    assert result.entry == ENTRY
    assert 86_395 <= await real_cache.redis.ttl(key) <= 86_400
    await real_cache.redis.pexpire(key, 1)
    await asyncio.sleep(0.02)
    assert not await real_cache.redis.exists(key)
    assert (await real_cache.search(PASSWORD_INTENT, vector)).entry is None


@pytest.mark.integration
async def test_real_paraphrase_hit(real_cache, minilm):
    assert cache_intent(PASSWORD) == cache_intent(PARAPHRASE) == PASSWORD_INTENT
    await real_cache.store(PASSWORD_INTENT, minilm.encode(PASSWORD), ENTRY)
    result = await real_cache.search(PASSWORD_INTENT, minilm.encode(PARAPHRASE))
    assert 0.95 <= result.similarity < 1
    assert result.entry == ENTRY


@pytest.mark.integration
async def test_real_dissimilar_miss_and_intent_prefilter(real_cache, minilm):
    await real_cache.store(PASSWORD_INTENT, minilm.encode(PASSWORD), ENTRY)
    unrelated = minilm.encode(UNRELATED)
    # Same filter intentionally exercises actual Redis similarity against the unrelated vector.
    result = await real_cache.search(PASSWORD_INTENT, unrelated)
    assert result.similarity < 0.80
    assert result.entry is None
    # A nearly identical vector cannot return an entry from another policy intent.
    result = await real_cache.search("staging_access", minilm.encode(PASSWORD))
    assert result.similarity is None
    assert result.entry is None


@pytest.mark.integration
async def test_existing_incompatible_schema_is_rejected(real_cache):
    await real_cache.redis.execute_command(
        "FT.CREATE", real_cache.index, "ON", "HASH", "PREFIX", 1, real_cache.prefix,
        "SCHEMA", "intent", "TAG", "vector", "VECTOR", "HNSW", 10,
        "TYPE", "FLOAT32", "DIM", 384, "DISTANCE_METRIC", "L2", "M", 16, "EF_CONSTRUCTION", 200,
    )
    with pytest.raises(ResponseError, match="Incompatible"):
        await real_cache.ensure_index()
    assert not real_cache.ready


@pytest.mark.integration
async def test_concurrent_index_creation_is_idempotent(real_cache):
    other = SemanticCache(real_cache.redis, real_cache.index.removeprefix("opspulse:").removesuffix(":idx"), 0.95)
    await asyncio.gather(real_cache.ensure_index(), other.ensure_index(), real_cache.ensure_index())
    assert real_cache.ready and other.ready
    await real_cache.verify_index()


@pytest.mark.integration
async def test_redis_quota_is_shared_and_expires(real_cache):
    namespace_id = f"test-{uuid4().hex}"
    first, second = Budget(real_cache.redis, namespace_id), Budget(real_cache.redis, namespace_id)
    outcomes = await asyncio.gather(*(limiter.allow("llm", 3, 10) for limiter in [first, second] * 6))
    assert sum(outcomes) == 3
    assert 0 < await real_cache.redis.ttl(first.prefix + "llm") <= 10
    assert not await second.allow("llm", 3, 10)
