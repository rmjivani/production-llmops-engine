import asyncio
import hashlib
import json
import math
from dataclasses import asdict, dataclass
from decimal import Decimal

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from src.cache.embedding import DIMENSION

TTL_SECONDS = 86_400
HNSW_M = 16
HNSW_EF_CONSTRUCTION = 200


def _index_fields(items: list) -> dict:
    return dict(zip(items[::2], items[1::2], strict=True))


def similarity_from_distance(distance: float) -> float:
    if not math.isfinite(distance) or not -1e-6 <= distance <= 2 + 1e-6:
        raise ValueError("Invalid cosine distance")
    return max(-1.0, min(1.0, 1.0 - distance))


@dataclass(frozen=True)
class CacheEntry:
    query: str
    response: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    generation_ms: float
    estimated_cost_usd: float

    @property
    def tokens_saved(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True)
class SearchResult:
    entry: CacheEntry | None = None
    similarity: float | None = None


class SemanticCache:
    def __init__(self, redis: Redis, namespace: str, threshold: float):
        self.redis = redis
        self.index = f"opspulse:{namespace}:idx"
        self.prefix = f"opspulse:{namespace}:entry:"
        self.max_distance = float(Decimal(1) - Decimal(str(threshold)))
        self.ready = False
        self.init_lock = asyncio.Lock()

    async def ensure_index(self) -> None:
        if self.ready:
            return
        async with self.init_lock:
            if self.ready:
                return
            try:
                await self.redis.execute_command(
                    "FT.CREATE", self.index, "ON", "HASH", "PREFIX", 1, self.prefix,
                    "SCHEMA", "intent", "TAG", "vector", "VECTOR", "HNSW", 10,
                    "TYPE", "FLOAT32", "DIM", DIMENSION, "DISTANCE_METRIC", "COSINE",
                    "M", HNSW_M, "EF_CONSTRUCTION", HNSW_EF_CONSTRUCTION,
                )
            except ResponseError as exc:
                if str(exc).lower() != "index already exists":
                    raise
            await self.verify_index()
            self.ready = True

    async def verify_index(self) -> None:
        try:
            info = _index_fields(await self.redis.execute_command("FT.INFO", self.index))
            definition = _index_fields(info[b"index_definition"])
            attributes = {
                fields[b"attribute"]: fields
                for fields in map(_index_fields, info[b"attributes"])
            }
            vector = {key.lower(): value for key, value in attributes[b"vector"].items()}
            expected = {
                b"identifier": b"vector", b"type": b"VECTOR", b"algorithm": b"HNSW",
                b"data_type": b"FLOAT32", b"dim": DIMENSION, b"distance_metric": b"COSINE",
                b"m": HNSW_M, b"ef_construction": HNSW_EF_CONSTRUCTION,
            }
            valid = (
                definition[b"key_type"] == b"HASH"
                and definition[b"prefixes"] == [self.prefix.encode()]
                and not info[b"index_options"]
                and attributes[b"intent"][b"type"] == b"TAG"
                and attributes[b"intent"][b"identifier"] == b"intent"
                and all(vector.get(field) == value for field, value in expected.items())
            )
        except (KeyError, TypeError, ValueError):
            valid = False
        except ResponseError:
            self.ready = False
            raise
        if not valid:
            self.ready = False
            raise ResponseError("Incompatible semantic cache index schema")

    async def search(self, intent: str, vector: bytes) -> SearchResult:
        await self.ensure_index()
        try:
            result = await self.redis.execute_command(
                "FT.SEARCH", self.index, f"(@intent:{{{intent}}})=>[KNN 1 @vector $vec AS distance]",
                "PARAMS", 2, "vec", vector, "SORTBY", "distance",
                "RETURN", 2, "entry", "distance", "DIALECT", 2,
            )
        except ResponseError:
            self.ready = False
            raise
        if len(result) < 3:
            return SearchResult()
        fields = dict(zip(result[2][::2], result[2][1::2], strict=True))
        distance = float(fields[b"distance"])
        similarity = similarity_from_distance(distance)
        if distance > self.max_distance or b"entry" not in fields:
            return SearchResult(similarity=similarity)
        return SearchResult(CacheEntry(**json.loads(fields[b"entry"])), similarity)

    async def store(self, intent: str, vector: bytes, entry: CacheEntry) -> str:
        await self.ensure_index()
        digest = hashlib.sha256(entry.query.encode()).hexdigest()
        key = f"{self.prefix}{digest}"
        async with self.redis.pipeline(transaction=True) as pipeline:
            pipeline.hset(key, mapping={
                "intent": intent, "vector": vector,
                "entry": json.dumps(asdict(entry), allow_nan=False),
            })
            pipeline.expire(key, TTL_SECONDS)
            await pipeline.execute()
        return key
