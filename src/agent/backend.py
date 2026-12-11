import asyncio
import hashlib
import json
from collections import OrderedDict
from dataclasses import asdict, dataclass
from time import perf_counter

from openai import AsyncOpenAI
from redis.exceptions import RedisError

from src.agent.budget import Budget
from src.agent.policy import POLICY_VERSION, SYSTEM_PROMPT, cache_intent, redact
from src.agent.tools import TOOLS, TOOL_FIELDS, run_tool
from src.cache.embedding import MODEL_FILE, MODEL_ID, MODEL_REVISION
from src.cache.semantic_cache import CacheEntry, SearchResult, SemanticCache
from src.config import Settings
from src.telemetry.tracing import RequestTrace, Telemetry

MAX_TOOL_ROUNDS = 2
EMBEDDING_MEMO_SIZE = 256


class AgentError(Exception):
    """Bounded, non-sensitive agent failure."""


class GenerationBudgetExceeded(AgentError):
    """The shared public provider-call quota has been used."""


class GenerationBudgetUnavailable(AgentError):
    """Public execution cannot verify the provider-call quota."""


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_prompt_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
            self.cached_prompt_tokens + other.cached_prompt_tokens,
        )

    def costs(self, rates: tuple[float, float, float]) -> dict[str, float]:
        rate_in, rate_cached, rate_out = rates
        input_cost = (
            (self.prompt_tokens - self.cached_prompt_tokens) * rate_in
            + self.cached_prompt_tokens * rate_cached
        ) / 1_000_000
        output_cost = self.completion_tokens * rate_out / 1_000_000
        return {"input": input_cost, "output": output_cost, "total": input_cost + output_cost}


@dataclass(frozen=True)
class Generation:
    response: str
    model: str
    usage: Usage
    estimated_cost_usd: float
    tool_calls: int
    complete: bool


def namespace(settings: Settings) -> str:
    identity = json.dumps((
        "schema-1", POLICY_VERSION, SYSTEM_PROMPT, settings.generation_model, settings.rates,
        settings.max_completion_tokens, MODEL_ID, MODEL_REVISION, MODEL_FILE,
    ))
    return f"{settings.cache_namespace}:{hashlib.sha256(identity.encode()).hexdigest()[:24]}"


class Backend:
    def __init__(self, settings: Settings, cache: SemanticCache, telemetry: Telemetry, embedder):
        self.settings = settings
        self.cache = cache
        self.telemetry = telemetry
        self.embedder = embedder
        self.embedding_vectors: OrderedDict[str, bytes] = OrderedDict()
        self.budget = Budget(cache.redis, settings.cache_namespace)
        self.openai = (
            AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=10, max_retries=0)
            if settings.openai_api_key else None
        )
        self.secrets = tuple(
            secret.get_secret_value() for secret in (
                settings.openai_api_key, settings.langfuse_public_key,
                settings.langfuse_secret_key, settings.app_access_token, settings.redis_url,
            ) if secret
        )

    async def generate(self, message: str, trace: RequestTrace, *, tools_allowed: bool) -> Generation:
        if self.openai is None:
            raise AgentError("Generation credentials unavailable")
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": message}]
        total = Usage()
        cost = 0.0
        tool_count = 0
        for iteration in range(MAX_TOOL_ROUNDS + 1):
            options = {}
            if tools_allowed and iteration < MAX_TOOL_ROUNDS:
                options = {"tools": TOOLS, "parallel_tool_calls": False}
            if self.settings.public_mode:
                try:
                    allowed = await self.budget.allow("llm", self.settings.max_llm_calls_per_day, 86_400)
                except RedisError:
                    raise GenerationBudgetUnavailable from None
                if not allowed:
                    raise GenerationBudgetExceeded
            with trace.span("LLM Generation", "generation", model=self.settings.generation_model,
                            metadata={"invocation": iteration + 1}) as observation:
                result = await self.openai.chat.completions.create(
                    model=self.settings.generation_model, messages=messages,
                    max_completion_tokens=self.settings.max_completion_tokens, **options,
                )
                if result.usage is None or not result.choices:
                    raise AgentError("Provider usage or response unavailable")
                details = result.usage.prompt_tokens_details
                usage = Usage(result.usage.prompt_tokens, result.usage.completion_tokens,
                              min(result.usage.prompt_tokens, (details.cached_tokens or 0) if details else 0))
                total += usage
                costs = usage.costs(self.settings.rates)
                cost += costs["total"]
                choice = result.choices[0]
                observation.update(
                    model=result.model,
                    usage_details={"input": usage.prompt_tokens - usage.cached_prompt_tokens,
                                   "input_cached": usage.cached_prompt_tokens,
                                   "output": usage.completion_tokens,
                                   "total": usage.prompt_tokens + usage.completion_tokens},
                    cost_details=costs,
                    output={"finish_reason": choice.finish_reason,
                            "response_characters": len(choice.message.content or "")},
                )

            answer = choice.message
            if not answer.tool_calls:
                if not answer.content:
                    raise AgentError("Provider returned no answer")
                response = redact(answer.content, self.secrets)
                if tool_count:
                    response = f"Simulated enterprise system\n\n{response}"
                return Generation(
                    response, result.model, total, cost,
                    tool_count, choice.finish_reason == "stop",
                )
            if not options or len(answer.tool_calls) != 1 or answer.tool_calls[0].type != "function":
                raise AgentError("Tool execution limit reached")
            messages.append(answer.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True))
            tool = answer.tool_calls[0]
            name = tool.function.name
            with trace.span("Tool Execution", "tool",
                            metadata={"tool": name if name in TOOL_FIELDS else "unknown"}) as observation:
                fixture = run_tool(name, tool.function.arguments)
                if "error" in fixture:
                    observation.error("simulated tool request rejected")
                messages.append({"role": "tool", "tool_call_id": tool.id, "content": json.dumps(fixture)})
                tool_count += 1
        raise AgentError("Tool execution limit reached")

    async def chat(self, message: str, session_id: str, force_refresh: bool = False) -> dict:
        trace = RequestTrace(self.telemetry)
        safe_message = redact(message, self.secrets)
        intent = cache_intent(message) if safe_message == message else None
        status = "MISS"
        reason = None
        candidate = SearchResult()
        vector = None
        embedding_memoized = None

        safe_input = {"intent": intent or "unclassified"}
        if intent:
            safe_input["policy_question"] = " ".join(message.lower().split())
        with trace.span("Agent Request", "agent", input=safe_input) as root:
            with self.telemetry.attributes(session_id):
                if force_refresh or not intent:
                    status, reason = "BYPASS", "force_refresh" if force_refresh else "ineligible"
                elif self.embedder is None:
                    status, reason = "BYPASS", "embedding_unavailable"
                with trace.span("Semantic Cache Lookup") as lookup:
                    if status != "BYPASS":
                        try:
                            with trace.span("Embedding Generation", "embedding", model=MODEL_ID) as embedding:
                                vector = self.embedding_vectors.get(message)
                                embedding_memoized = vector is not None
                                if vector is None:
                                    vector = await asyncio.to_thread(self.embedder.encode, message)
                                    self.embedding_vectors[message] = vector
                                self.embedding_vectors.move_to_end(message)
                                if len(self.embedding_vectors) > EMBEDDING_MEMO_SIZE:
                                    self.embedding_vectors.popitem(last=False)
                                embedding.update(metadata={"memoized": embedding_memoized})
                            with trace.span("Redis Vector Search"):
                                candidate = await self.cache.search(intent, vector)
                        except (RedisError, ValueError, RuntimeError, KeyError, TypeError):
                            lookup.error("semantic cache unavailable")
                            status, reason = "BYPASS", "cache_unavailable"
                    if candidate.entry is not None:
                        status = "HIT"
                    lookup.update(metadata={"cache_status": status, "reason": reason,
                                            "similarity": candidate.similarity})

                if candidate.entry is not None:
                    response = candidate.entry.response
                    model = candidate.entry.model
                    usage = Usage()
                    generation_ms = 0.0
                    cost = 0.0
                    tool_calls = 0
                else:
                    started = perf_counter()
                    generated = await self.generate(safe_message, trace, tools_allowed=intent is None)
                    generation_ms = (perf_counter() - started) * 1000
                    response, model, usage, cost, tool_calls = (
                        generated.response, generated.model, generated.usage,
                        generated.estimated_cost_usd, generated.tool_calls,
                    )
                    if (status == "MISS" and vector is not None and generated.complete
                            and model == self.settings.generation_model
                            and not tool_calls and "[redacted]" not in response):
                        with trace.span("Cache Update") as update:
                            try:
                                await self.cache.store(intent, vector, CacheEntry(
                                    message, response, model, usage.prompt_tokens, usage.completion_tokens,
                                    generation_ms, cost,
                                ))
                            except (RedisError, ValueError):
                                update.error("semantic cache write unavailable")
                root.update(
                    output={"response_characters": len(response)},
                    metadata={"cache_status": status, "bypass_reason": reason, "model": model,
                              "prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
                              "estimated_cost_usd": cost, "tool_calls": tool_calls},
                )

        latency = trace.elapsed_ms()
        saved = candidate.entry
        return {
            "response": response,
            "cache_status": status,
            "bypass_reason": reason,
            "similarity": candidate.similarity,
            "embedding_memoized": embedding_memoized,
            "latency_ms": latency,
            "model": model,
            **asdict(usage),
            "generation_latency_ms": generation_ms,
            "estimated_generation_cost_usd": cost,
            "tokens_saved": saved.tokens_saved if saved else 0,
            "estimated_cost_saved_usd": saved.estimated_cost_usd if saved else 0,
            "estimated_latency_saved_ms": max(0, saved.generation_ms - latency) if saved else 0,
            "original_generation": asdict(saved) if saved else None,
            "trace_id": trace.trace_id,
            "trace_url": self.telemetry.trace_url(trace.trace_id),
            "tool_calls": tool_calls,
            "spans": [asdict(span) for span in trace.spans],
        }
