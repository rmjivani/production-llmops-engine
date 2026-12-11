import asyncio
import hmac
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, PermissionDeniedError
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, field_validator
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from src.agent.backend import AgentError, Backend, GenerationBudgetExceeded, GenerationBudgetUnavailable, namespace
from src.cache.embedding import MiniLM
from src.cache.semantic_cache import SemanticCache
from src.config import Settings
from src.telemetry.tracing import Telemetry

STATIC = Path(__file__).with_name("static")
BODY_LIMIT = 8192
BODY_TIMEOUT = 5
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
    session_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    force_refresh: bool = False

    @field_validator("message")
    @classmethod
    def reject_control_characters(cls, value: str) -> str:
        if any((ord(char) < 32 and char not in "\t\n\r") or char == "\x7f" for char in value):
            raise ValueError("Unexpected control character")
        return value


@dataclass
class Metrics:
    total_queries: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    cache_bypasses: int = 0
    total_tokens_saved: int = 0
    estimated_latency_saved_ms: float = 0
    estimated_cost_saved_usd: float = 0

    def add(self, result: dict) -> None:
        self.total_queries += 1
        status = result["cache_status"]
        self.cache_hits += status == "HIT"
        self.cache_misses += status == "MISS"
        self.cache_bypasses += status == "BYPASS"
        self.total_tokens_saved += result["tokens_saved"]
        self.estimated_latency_saved_ms += result["estimated_latency_saved_ms"]
        self.estimated_cost_saved_usd += result["estimated_cost_saved_usd"]

    def snapshot(self) -> dict:
        return {**asdict(self), "cache_hit_rate": self.cache_hits / max(1, self.total_queries)}


class MinuteLimit:
    def __init__(self, maximum: int):
        self.maximum = maximum
        self.window = -1
        self.count = 0

    def allow(self) -> bool:
        window = int(monotonic() // 60)
        if window != self.window:
            self.window, self.count = window, 0
        if self.count >= self.maximum:
            return False
        self.count += 1
        return True


async def read_chat(request: Request) -> ChatInput:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    body = bytearray()
    async with asyncio.timeout(BODY_TIMEOUT):
        async for chunk in request.stream():
            if len(body) + len(chunk) > BODY_LIMIT:
                raise HTTPException(413, "Request body exceeds the size limit")
            body.extend(chunk)
    try:
        return ChatInput.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid message, session_id or force_refresh") from None


def authorize(request: Request) -> None:
    settings = request.app.state.settings
    token = settings.app_access_token
    if token:
        expected = f"Bearer {token.get_secret_value()}".encode()
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), expected):
            raise HTTPException(401, "Access token required", headers={"WWW-Authenticate": "Bearer"})


def create_app(settings: Settings | None = None, embedder_factory=MiniLM) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            config = settings or Settings()
            redis = Redis.from_url(
                config.redis_url.get_secret_value(), socket_connect_timeout=0.35, socket_timeout=0.35,
                retry=Retry(NoBackoff(), 0), protocol=2,
            )
        except (ValidationError, ValueError):
            raise RuntimeError("Invalid application configuration") from None
        telemetry = Telemetry(config)
        cache = SemanticCache(redis, namespace(config), config.semantic_cache_threshold)
        try:
            try:
                await cache.ensure_index()
            except RedisError:
                pass
            try:
                embedder = await asyncio.to_thread(embedder_factory, config.embedding_model_dir)
            except Exception:
                embedder = None
            await telemetry.resolve_project()
            backend = Backend(config, cache, telemetry, embedder)
            app.state.settings = config
            app.state.backend = backend
            app.state.metrics = Metrics()
            app.state.limit = MinuteLimit(config.chat_requests_per_minute)
            app.state.slots = asyncio.Semaphore(config.max_concurrent_chats)
            try:
                yield
            finally:
                if backend.openai is not None:
                    await backend.openai.close()
        finally:
            await redis.aclose()
            await telemetry.close()

    app = FastAPI(title="OpsPulse", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def secure_response(request: Request, call_next):
        if not request.app.state.settings.public_mode and request.url.hostname not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Local access only"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.get("/")
    async def cockpit():
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    async def health():
        backend = app.state.backend
        redis_ok = False
        index_ok = False
        try:
            redis_ok = bool(await backend.cache.redis.ping())
            if backend.cache.ready:
                await backend.cache.verify_index()
            else:
                await backend.cache.ensure_index()
            index_ok = True
        except RedisError:
            pass
        ready = redis_ok and index_ok and backend.embedder is not None
        payload = {
            "status": "ok" if ready else "degraded",
            "redis": redis_ok, "vector_index": index_ok,
            "embedding": backend.embedder is not None,
            "generation_configured": backend.openai is not None,
            "trace_project_resolved": backend.telemetry.project_resolved,
        }
        return JSONResponse(payload, status_code=200 if ready else 503)

    @app.get("/metrics")
    async def metrics(request: Request):
        authorize(request)
        return app.state.metrics.snapshot()

    @app.post("/api/chat")
    async def chat(request: Request):
        authorize(request)
        try:
            payload = await read_chat(request)
            if app.state.slots.locked():
                raise HTTPException(429, "Request limit reached", headers={"Retry-After": "10"})
            async with app.state.slots:
                settings = app.state.settings
                backend = app.state.backend
                if settings.public_mode:
                    allowed = await backend.budget.allow("chat", settings.chat_requests_per_minute, 60)
                else:
                    allowed = app.state.limit.allow()
                if not allowed:
                    raise HTTPException(429, "Request limit reached", headers={"Retry-After": "60"})
                async with asyncio.timeout(app.state.settings.request_timeout_seconds):
                    result = await backend.chat(**payload.model_dump())
        except (TimeoutError, APITimeoutError):
            raise HTTPException(504, "The request timed out") from None
        except (AuthenticationError, PermissionDeniedError):
            raise HTTPException(503, "Generation provider authentication failed") from None
        except GenerationBudgetExceeded:
            raise HTTPException(429, "Generation budget reached", headers={"Retry-After": "3600"}) from None
        except (GenerationBudgetUnavailable, RedisError):
            raise HTTPException(503, "Request budget is unavailable") from None
        except (APIStatusError, APIConnectionError, AgentError):
            raise HTTPException(502, "The generation service could not complete this request") from None
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(500, "The assistant could not complete this request") from None
        app.state.metrics.add(result)
        return result

    return app


app = create_app()
