# OpsPulse recording reference

Status **PENDING**. Capture the running local service and actual request outputs. The repository is `/Users/rizwan/Documents/AD331/production-llmops-engine`. File paths below are relative to that checkout.

## Source stops

| Topic | File and line |
| --- | --- |
| User request and architectural flow | `ai_prompt_log.md:37`, `README.md:7` |
| Compose networking and runtime user | `docker-compose.yml:2`, `Dockerfile:29` |
| Input and health checks | `src/main.py:31`, `src/main.py:169`, `src/main.py:198` |
| Cache eligibility and namespace | `src/agent/policy.py:48`, `src/agent/backend.py:68` |
| Model inference and vector type | `src/cache/embedding.py:52` |
| Distance conversion, HNSW creation, KNN query | `src/cache/semantic_cache.py:22`, `src/cache/semantic_cache.py:58`, `src/cache/semantic_cache.py:108` |
| Agent, provider call, and measured executions | `src/agent/backend.py:95`, `src/agent/backend.py:164` |
| OpenTelemetry context and SDK link | `src/telemetry/tracing.py:55`, `src/telemetry/tracing.py:102`, `src/telemetry/tracing.py:112` |
| Cockpit form, waterfall and responsive layout | `src/static/index.html:41`, `src/static/app.js:45`, `src/static/style.css:85` |
| Actual Redis and live OpenAI tests | `tests/test_semantic_cache.py:160`, `tests/test_live_providers.py:20` |
| Baseline trace-link and vector-schema findings | `audit/initial_ai_audit.md:7`, `audit/initial_ai_audit.md:27` |
| Railway requirements | `README.md:165`, `deploy/redis/Dockerfile:1` |

## Terminal and cockpit sequence

Inspect the current environment and recorded evidence first.

```bash
cd /Users/rizwan/Documents/AD331/production-llmops-engine
docker compose config --quiet
docker compose ps
curl -fsS http://127.0.0.1:8020/health
docker compose exec -T app id
git log --oneline -6
uv run --locked pytest -q -m 'not integration and not live'
docker compose -f docker-compose.yml -f deploy/compose.qa.yml run --rm qa
```

At recording time, use a fresh local cache namespace to show a cold miss, once fresh generation is authorized for the recording. This replaces the existing app container without deleting the Redis volume.

```bash
CACHE_NAMESPACE="recording-$(date +%s)" docker compose up -d --no-build
curl -fsS http://127.0.0.1:8020/health
```

Open [the local cockpit](http://127.0.0.1:8020/) and execute the following in order.

1. With bypass cleared, send **Can you explain the company password reset procedure?** Show CACHE MISS, measured duration, provider usage and the LLM and cache-update spans.
2. Send **Could you explain the company password reset procedure?** Show CACHE HIT and the actual similarity. The verified final run reported 0.99152779579163, 451 estimated tokens saved, zero new provider tokens and $0.0002968 estimated API savings.
3. Repeat the second query to show the memoized warm path, the updated metrics, and an actual four-span waterfall. Depending on load, durations will vary.
4. Check **Force Cache Bypass**, resend the second query, and show CACHE BYPASS with fresh provider usage. Clear the checkbox.
5. Send **Use the incident_status tool to check incident INC-1042.** Show the simulation label, CACHE BYPASS, two LLM Generation observations, and Tool Execution.
6. Open **Inspect trace** and show the project trace with its real parent and child observations. The verification key was write-capable. Use a Langfuse project member login with traces access for the dashboard or obtain a project-scoped verification key with `traces:read`.

After a successful seed, the benchmark and export check can run without another paid generation.

```bash
docker compose exec -T app python - < scripts/benchmark_cache.py
docker compose exec -T app python - < scripts/verify_langfuse_delivery.py
git show ebc00e6:src/telemetry/tracing.py
git diff ebc00e6..03d2bbb -- src/telemetry/tracing.py src/cache/semantic_cache.py
```

The benchmark makes 28 bounded cache requests across warm-up, measurement and first-seen cases, so use a fresh request-rate window. During recording, keep the private dotenv file, secret configuration screens, and verbose environment output off camera.

## Manual screenshot checklist

1. Compose status and HTTP 200 health, with the non-root UID visible.
2. Cold miss with provider usage, estimated cost, and cache-update span.
3. Semantic paraphrase hit with similarity, counters and Redis waterfall.
4. Force-bypass request with checkbox and fresh generation visible.
5. Simulated incident result with simulation label and Tool Execution.
6. Langfuse miss trace with nested lookup spans and provider usage, plus a hit trace without an LLM observation. Capture after authenticating as a project member with trace access.
7. Test counts and measured benchmark summary.
8. Railway HTTPS health and the private Redis topology after authorized deployment.

The four measured local trace IDs are in [the live provider output](../evidence/pytest_live_openai_langfuse.txt). [The OTLP delivery record](../evidence/langfuse_otlp_delivery.json) contains the trace that received HTTP 200 with zero rejected spans. No new screenshots have been created.
