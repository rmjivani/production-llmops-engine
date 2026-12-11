# OpsPulse

OpsPulse is AD331’s enterprise IT operations assistant. It answers synthetic IT policy questions and looks up incidents and service health in read-only simulated systems. FastAPI serves an operations cockpit with live cache outcomes, provider usage, estimated savings, and a measured execution waterfall.

The verified local stack runs at [127.0.0.1:8020](http://127.0.0.1:8020/). Railway deployment and the video recording are **PENDING**.

## Architecture

```mermaid
flowchart LR
    B["Browser / API client"]
    B --> L["Local loopback :8020"]
    B -.-> E["Planned Railway TLS edge load balancer"]
    L --> A["FastAPI / Uvicorn app container"]
    E -.-> A
    A --> M["MiniLM CPU inference and vector memo"]
    A --> R["Private Redis Stack / RediSearch HNSW"]
    R --> V["Persistent volume at /data"]
    A --> O["OpenAI GPT-4.1-mini"]
    A --> T["Read-only incident and health fixtures"]
    A -. "Batched OTLP/HTTP" .-> F["Configured Langfuse Cloud project"]
```

- **Local.** Compose publishes the app on IPv4 loopback only. Redis joins an internal network with no host port. The app joins that network and a separate egress network for provider calls.
- **Planned Railway topology.** The TLS edge will route HTTP to the FastAPI container. Redis will run in the same Railway environment with authenticated access over the private mesh and a persistent volume. The Redis Dockerfile builds from the same Redis Stack image verified locally. [Railway private networking](https://docs.railway.com/networking/private-networking)

### Cache lifecycle

1. The API authenticates and bounds the request. The backend classifies the text using an anchored allowlist of static procedures for password resets, staging Kubernetes access, and VPN setup.
2. An eligible request obtains a normalized 384-dimensional vector from the CPU encoder or its 256-entry, process-local vector memo. Redis searches HNSW using a policy-intent tag before nearest-neighbor lookup.
3. On a hit, the backend returns the stored answer and original-generation metadata. On a miss it calls OpenAI, attributes the provider-reported usage, and atomically stores an eligible complete answer and its 24-hour TTL.
4. Force refresh, status lookups, session-specific questions, PII, negation, mixed intent, and unmatched phrasings bypass both cache reads and writes. A failed dependency during lookup also bypasses caching locally. Failed writes retain the fresh response. Only the simulated read-only tools can run. Their results always carry a simulation label.

The pinned model is `sentence-transformers/all-MiniLM-L6-v2` at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The app uses the ARM64 INT8 ONNX export on ARM64 and the portable FP32 ONNX export elsewhere. Quantization applies to model weights. In both cases, attention-mask mean pooling and L2 normalization produce 384 little-endian FLOAT32 components for Redis. Model and tokenizer checksums are verified before warm-up. [MiniLM repository and model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

The index uses `HNSW`, `M=16`, `EF_CONSTRUCTION=200`, `COSINE`, and `KNN 1` with RediSearch dialect 2. Redis returns cosine distance `d`. The API displays cosine similarity `s = 1 - d`. The default acceptance rule `d ≤ 0.05` is equivalent to `s ≥ 0.95`. Configured thresholds can be stricter. A namespace fingerprint isolates schemas, prompts, policy versions, effective generation model, pricing, output limits, and embedding artifacts. Index creation tolerates concurrent creation and verifies the resulting schema with `FT.INFO`. [Redis vector search](https://redis.io/docs/latest/develop/ai/search-and-query/query/vector-search/)

Each entry stores its source query and response, original model, input and output tokens, generation time, and estimated generation cost. Similarity is relative to the incoming query and is calculated at lookup. On a hit, the original token sum gives the estimated tokens saved. The vector memo stores only embeddings of allowlisted policy text and each request still uses Redis for answer retrieval.

### Trace structure

```text
Agent Request
├── Semantic Cache Lookup
│   ├── Embedding Generation
│   └── Redis Vector Search
├── LLM Generation       (one observation per provider call)
├── Tool Execution       (when a simulated function runs)
└── Cache Update         (when an eligible result is written)
```

Langfuse Python SDK 5.3.0 creates the active OpenTelemetry context. Async spans use that context, including the embedding task dispatched via `asyncio.to_thread`. A session hash is attached to the trace. The telemetry records safe policy input or a classification label and output summaries such as character count and completion status. Request text outside the allowlist, free-form model output, raw tool arguments, and provider exception messages stay out of telemetry.

OpenTelemetry transmits batches in the background. `Telemetry.close()` shuts down the exporter when Uvicorn stops. `Telemetry.flush()` is available for verification. The SDK resolves the actual project and builds the trace URL. `trace_url` is null when the project cannot be resolved. [Langfuse Python SDK](https://python.reference.langfuse.com/langfuse)

## Run locally

Use Docker, Docker Compose v2 or newer, Git, and uv. This workspace already has a private `.env`. For a new checkout, create it from `.env.example`, restrict access to the owner, and configure project-scoped API keys and the correct Langfuse region.

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8020/health
```

Use `APP_PORT` if host port 8020 is occupied. The app container listens on port 8000 locally. The image uses digest-pinned Python and uv base images, a locked dependency install, and preloads the pinned model. The runtime is offline for model downloads, runs as UID 10001 `appuser`, and uses `exec` so Uvicorn receives termination signals. Compose uses a read-only root filesystem, a temporary `/tmp`, no Linux capabilities for the app, and health-gated startup.

For development with an already reachable Redis Stack instance, put its URL in the private `.env` and run the application directly.

```bash
uv python install 3.11
uv sync --locked
uv run --locked uvicorn src.app:app --host 127.0.0.1 --port 8020 --no-access-log
```

### API and metrics

| Route | Contract |
| --- | --- |
| `GET /` | Responsive chat and request execution cockpit |
| `GET /health` | HTTP 200 when Redis, the verified vector schema, and MiniLM are ready. Returns HTTP 503 when one is unavailable. Provider flags report configuration and project resolution. |
| `GET /metrics` | Successful query totals, hit/miss/bypass counts, cumulative estimated savings, and cache hit rate |
| `POST /api/chat` | JSON with `message`, `session_id`, and optional boolean `force_refresh` |

```bash
curl -fsS http://127.0.0.1:8020/api/chat \
  -H 'Content-Type: application/json' \
  --data '{"message":"Can you explain the company password reset procedure?","session_id":"local-demo","force_refresh":false}'
```

- The response includes the answer, cache status and optional similarity, actual backend duration, current provider tokens and estimated cost, original generation details on hits, estimated savings, trace ID, URL, and measured spans. `embedding_memoized` identifies whether MiniLM inference was required.
- `latency_ms` starts on entry to the chat backend and includes the executed spans and local processing. The benchmark records HTTP round-trip time separately. Its span measurements use a monotonic clock.
- Prompt tokens include provider-cached prompt tokens. Completion tokens are the actual provider-returned counts. The request sums usage and cost across invocations. A cache hit uses zero new provider tokens. Token and cost savings use the original cached generation as an estimate of the avoided call.
- Default standard GPT-4.1-mini estimates are USD $0.40 per million uncached input tokens, $0.10 per million cached input tokens, and $1.60 per million output tokens. These estimates exclude project discounts, taxes, and infrastructure costs. All three rates are required for an alternate model. OpenAI lists the default snapshot as deprecated with a January 14, 2027 shutdown date. Configure and verify a supported replacement and its rates before that date. [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini) · [OpenAI deprecation schedule](https://developers.openai.com/api/docs/deprecations)
- Estimated latency saved on a hit is the greater of zero and the cached original generation time minus the current backend time. Hit rate divides hits by all successful requests, including bypasses. Totals reset with the app process, and failed requests do not add to them.

### Environment reference

| Variable | Default or requirement | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Required for generation and public mode | OpenAI project key |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Default resolves to `gpt-4.1-mini-2025-04-14`. Use an explicit model snapshot when available for reliable cache isolation. |
| `OPENAI_INPUT_USD_PER_MILLION` | `0.40` for default model | Uncached input rate |
| `OPENAI_CACHED_INPUT_USD_PER_MILLION` | `0.10` for default model | Provider-cached input rate |
| `OPENAI_OUTPUT_USD_PER_MILLION` | `1.60` for default model | Completion rate |
| `LANGFUSE_PUBLIC_KEY` | Required for Cloud traces | Configured project’s public API key |
| `LANGFUSE_SECRET_KEY` | Required for Cloud traces | Configured project secret |
| `LANGFUSE_BASE_URL` | Project’s HTTPS regional origin | Primary regional API origin. SDK fallback is `https://cloud.langfuse.com`. |
| `LANGFUSE_HOST` | Unset | Regional API origin alias used when `LANGFUSE_BASE_URL` is empty |
| `LANGFUSE_TRACING_ENABLED` | `true` | Enables SDK export when both keys are present |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Redis Stack URL. Compose supplies `redis://redis:6379/0`. Set an authenticated private URL in Railway. |
| `SEMANTIC_CACHE_THRESHOLD` | `0.95` | Minimum similarity, range 0.95–1.00 |
| `CACHE_NAMESPACE` | `local` | Deployment/cache prefix and shared public budget scope |
| `EMBEDDING_MODEL_DIR` | Unset | Optional directory of matching pinned model and tokenizer files for direct execution |
| `PUBLIC_MODE` | `false` | Enables shared Redis rate controls and requires a bearer credential |
| `APP_ACCESS_TOKEN` | Required in public mode | At least 32 characters. Protects chat and metrics when set. |
| `CHAT_REQUESTS_PER_MINUTE` | `30` | Request limit per app in local mode and per Redis namespace in public mode |
| `MAX_LLM_CALLS_PER_DAY` | `120` | Public mode shared provider-call quota per 24-hour window, including tool-loop calls |
| `MAX_CONCURRENT_CHATS` | `4` | In-flight requests per process |
| `REQUEST_TIMEOUT_SECONDS` | `25` | Overall generation/backend timeout after parsing |
| `MAX_COMPLETION_TOKENS` | `400` | Provider completion cap per invocation |
| `APP_PORT` | `8020` | Compose host port |
| `PORT` | `8000` | Container listen port. Railway may inject it. |
| `REDIS_PASSWORD` | Cloud Redis service only | At least 32 URL-safe characters. Supplied via platform secrets. |

Docker sets `HF_HOME`, `HF_HUB_OFFLINE`, and `HF_HUB_DISABLE_TELEMETRY` for the baked model. `OPSPULSE_TEST_REDIS_URL` enables Redis integration tests, and `OPSPULSE_RUN_LIVE=1` enables the bounded live provider test against `OPSPULSE_LIVE_URL` (default loopback port 8020). `OPSPULSE_CHROMIUM_EXECUTABLE` overrides the browser verification script’s executable path.

## Test and benchmark

```bash
uv run --locked pytest -vv -m 'not integration and not live'
docker compose -f docker-compose.yml -f deploy/compose.qa.yml run --rm --build qa
# Use a fresh CACHE_NAMESPACE with an empty password-policy index before this opt-in suite.
OPSPULSE_RUN_LIVE=1 uv run --locked pytest -vv -s -m live --tb=short
# Run after the live seed succeeds and the local rate window has capacity.
docker compose exec -T app python - < scripts/benchmark_cache.py
docker compose exec -T app python - < scripts/verify_langfuse_delivery.py
```

The final deterministic run passed **39** tests and the container-based Redis Stack and MiniLM run passed **7**. The live run completed the four HTTP scenarios and four OpenAI invocations. The pytest case failed when Observations API read-back returned HTTP 403 for missing `traces:read`. The separate Langfuse OTLP check explicitly flushed a real cache-hit trace and received HTTP 200 with zero rejected spans. A project member with trace access can inspect the stored observations directly. The 47-test total comprises 46 passing deterministic/integration cases and one live case blocked at read-back. Saved evidence masks the trace URL’s project segment because it matches a configured variable. The authenticated cockpit provides the exact SDK URL.

The final ARM64 bench used 20 sequential repeat hits after three warm-ups, plus five distinct input spellings that required real encoding. Times are milliseconds.

| Measurement | Median | p95 |
| --- | ---: | ---: |
| Direct MiniLM encode, separate from the HTTP request | 22.78 | 32.70 |
| Request embedding span with memoized vector | 0.12 | 0.68 |
| Redis vector search | 0.74 | 2.67 |
| Warm backend cache hit with memoized vector | 1.64 | 5.36 |
| Warm client HTTP round trip | 4.73 | 13.07 |
| Backend hit with a first-seen query vector | 22.83 | 48.00 |

The measured warm Redis and backend p95 targets passed. First-seen query vectors still showed slower tail latency. The earlier FP32 path without vector memoization measured Redis p95 1.13 ms and backend p95 130.48 ms in the same local environment. The benchmark covers one local machine and sequential calls.

| Demo pair | Real cosine similarity |
| --- | ---: |
| “Can you explain the company password reset procedure?” / “Could you explain the company password reset procedure?” | 0.99152780 from live Redis |
| “What is the company password reset procedure?” / “What is the company's password reset procedure?” | 0.98431373 from direct MiniLM |
| “Can you explain the staging Kubernetes access procedure?” / “Could you explain the staging Kubernetes access procedure?” | 0.98831522 from direct MiniLM |
| “Can you explain the corporate VPN configuration procedure?” / “Could you explain the corporate VPN configuration procedure?” | 0.99213195 from direct MiniLM |

The unrelated reset vs. staging-access pair measured 0.36534739. The equivalent “Can you explain…” vs. “What is…” reset wording measured 0.94469810 and remains below the threshold. The results demonstrate behavior for these pairs. Other phrasings and possible collisions remain an evaluation concern.

## Railway deployment plan

Deployment is **PENDING**. Proceed once an authorized project owner approves a deployment budget and a private staging environment.

1. Configure two Railway container services in one environment and region. Deploy Redis from [deploy/redis/Dockerfile](deploy/redis/Dockerfile) using `deploy/redis` as the build context. Attach a persistent volume at `/data`, supply a generated URL-safe `REDIS_PASSWORD` via sealed configuration, and keep public networking and TCP proxying disabled. The authenticated image’s local smoke check exercised RediSearch index creation and the ACL-limited budget script. [Railway volumes](https://docs.railway.com/volumes)
2. Configure the app service to build the root [Dockerfile](Dockerfile) and set its readiness path to `/health`. Set `PUBLIC_MODE=true`, a strong `APP_ACCESS_TOKEN`, a unique `CACHE_NAMESPACE`, and `REDIS_URL` using the private Redis DNS address, port 6379, default username, and the configured Redis password. Supply OpenAI and Langfuse project keys and the actual regional origin via the service’s secret configuration. Set spend alerts/limits, a deployment-aligned provider quota, and gateway access controls. Start with one replica for consistent cockpit counters. [Railway healthchecks](https://docs.railway.com/deployments/healthchecks)
3. When authorized to upload, a linked CLI can apply code to the existing services with `railway up ./deploy/redis --path-as-root --service redis` and `railway up --service opspulse`. Retain the Git and Railway ignore rules. Verify the private app and Redis readiness and project trace permissions, then enable only the app’s HTTPS domain at the edge. [Railway CLI deployment](https://docs.railway.com/cli/deploying)
4. Initial sizing estimate is 1 vCPU and 512 MiB–1 GiB RAM for the app, 0.5 vCPU and 512 MiB RAM for Redis, and a 1 GiB Redis volume. Verify runtime consumption with Railway metrics. A planning scenario averaging a combined 0.6 GB RAM and 0.10 vCPU with 1 GB of storage is about USD $8.15/month before egress and provider charges. Current posted rates and minimum plan charges apply. [Railway pricing](https://docs.railway.com/pricing)

Local access is loopback-restricted. Public mode requires a bearer token and uses Redis-backed request and provider-call limits shared across replicas. Provider quota checks fail closed, cache access uses bounded timeouts, and the app caps body size (8 KiB), message length (1,200), concurrent requests, completion tokens and tool rounds. The cockpit inserts model content with `textContent`, uses a restrictive Content Security Policy, and keeps typed authorization tokens in memory. Review access, retention, DLP and tenant isolation before using real enterprise data.

## AI audit and limitations

The exact initial request is in [ai_prompt_log.md](ai_prompt_log.md). Commit `ebc00e6273150bff3c83e891d47b1245bce2fe2b` preserves the initial implementation. The audit covers incorrect SDK URL handling, schema validation, shared provider budgets, deployment-scoped security, observed embedding performance, and a live tool-labeling regression. Each finding has initial and corrected code and verification evidence. [Technical audit](audit/initial_ai_audit.md)

- Cached answers are limited to three synthetic policies. There is no session conversation history. Operational fixture results are static simulations.
- Counters and the vector memo are process-local. Redis uses a single persistent node in this configuration. The production cloud scale and decoupled metrics storage are unverified.
- Redaction detects recognizable identifiers and known secret values. Arbitrary personal data should stay out of requests. Free-form inputs still go to the LLM after best-effort redaction.
- Only the ARM64 runtime has local performance evidence. The FP32 portable model remains a compatibility option with separate vector namespaces.
- Langfuse recorded an actual OTLP delivery acknowledgement. Dashboard read-back requires the project’s `traces:read` permission. Deployment and recording remain pending.

## Evidence

| Artifact | Contains |
| --- | --- |
| [Deterministic pytest](evidence/pytest_deterministic.txt) | Individual outcomes and full summary |
| [Redis Stack integration pytest](evidence/pytest_redis_stack_integration.txt) | Exact, paraphrase and unrelated matches, TTL, index validation, health and shared limits |
| [Live provider pytest](evidence/pytest_live_openai_langfuse.txt) | Real response measurements and trace IDs, with masked project segments and the read permission failure |
| [Initial live labeling regression](evidence/pytest_live_initial_simulated_label_regression.txt) | Reproduced issue before application-level simulation labeling |
| [Langfuse delivery](evidence/langfuse_otlp_delivery.json) | Real project trace and OTLP HTTP acknowledgement |
| [Warm benchmark](evidence/benchmark_warm_semantic_cache.json) | Cosine pairs, duration distributions and raw samples |
| [FP32 benchmark](evidence/benchmark_fp32_uncached_embeddings.json) | Pre-tuning timings and raw samples |
| [MiniLM export comparison](evidence/minilm_export_comparison.txt) | Real FP32 and ARM64 INT8 comparison |
| [Compose build](evidence/docker_compose_build.txt) and [container checks](evidence/container_health_and_isolation.txt) | Build, health, UID, networking and loaded Redis modules |
| [Cloud Redis smoke](evidence/cloud_redis_container_smoke.txt) | Authenticated local cloud-image verification |
| [Secret exclusion](evidence/secret_exclusion.txt) | Value-free Git and image-layer checks |
| [Browser verification](evidence/browser_cockpit_verification.txt) | Chromium checks against the live cockpit |
| [Final audit](audit/OpsPulse_Final_Local_Audit.txt) and [recording reference](audit/OpsPulse_Recording_Reference.md) | Rubric status, remaining prerequisites and exact recording steps |
