import os
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.cache.embedding import MiniLM
from src.cache.semantic_cache import SemanticCache

PASSWORD = "Can you explain the company password reset procedure?"
PARAPHRASE = "Could you explain the company password reset procedure?"
UNRELATED = "What is the company staging Kubernetes access procedure?"


@pytest.fixture(scope="session")
def integration_url():
    url = os.getenv("OPSPULSE_TEST_REDIS_URL")
    if not url:
        pytest.skip("set OPSPULSE_TEST_REDIS_URL for real Redis Stack tests")
    return url


@pytest.fixture(scope="session")
def minilm(integration_url):
    return MiniLM()


@pytest.fixture
async def real_cache(integration_url):
    redis = Redis.from_url(integration_url, protocol=2)
    cache = SemanticCache(redis, f"test-{uuid4().hex}", 0.95)
    try:
        yield cache
    finally:
        # Only remove the randomly named index this fixture owns.
        indexes = await redis.execute_command("FT._LIST")
        if cache.index.encode() in indexes:
            await redis.execute_command("FT.DROPINDEX", cache.index, "DD")
        await redis.aclose()
