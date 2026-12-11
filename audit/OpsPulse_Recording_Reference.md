# OpsPulse recording reference

Video status **PENDING**. The [Railway production cockpit](https://opspulse-api-production-a7ccbdfc.up.railway.app/) and [local cockpit](http://127.0.0.1:8020/) are both running. Record the production URL in the browser. Use the private token file `.opspulse/railway-access-token` for the cockpit’s access prompt and keep the value off screen.

## Repository and source stops

Repository path `/Users/rizwan/Documents/AD331/production-llmops-engine`. The following paths and line numbers are relative to that checkout.

| Topic | File and line |
| --- | --- |
| Original request and architecture | `ai_prompt_log.md:37`, `README.md:7` |
| Actual Railway deployment and benchmark | `README.md:166`, `README.md:183` |
| Non-root multi-stage image and Redis startup verification | `Dockerfile:29`, `deploy/redis/start.sh:29` |
| HTTPS health, request validation, and chat API | `src/main.py:169`, `src/main.py:31`, `src/main.py:198` |
| Cache eligibility and namespace | `src/agent/policy.py:48`, `src/agent/backend.py:68` |
| MiniLM and actual Redis vector search | `src/cache/embedding.py:52`, `src/cache/semantic_cache.py:108` |
| Agent model calls and measured timings | `src/agent/backend.py:95`, `src/agent/backend.py:164` |
| Nested observations, SDK URL, and delivery receipts | `src/telemetry/tracing.py:56`, `src/telemetry/tracing.py:117`, `src/telemetry/delivery.py:47` |
| Cockpit form, waterfall and mobile layout | `src/static/index.html:41`, `src/static/app.js:45`, `src/static/style.css:85` |
| Redis integration and production verification | `tests/test_semantic_cache.py:160`, `scripts/verify_railway_production.py:34` |
| Initial tracing and schema audit findings | `audit/initial_ai_audit.md:7`, `audit/initial_ai_audit.md:27` |

## Terminal and browser sequence

```bash
cd /Users/rizwan/Documents/AD331/production-llmops-engine
railway service list --json
railway private-network status -s opspulse-redis -e production --json
railway domain list -s opspulse-redis -e production --json
railway tcp-proxy -s opspulse-redis -e production --json list
curl -fsS https://opspulse-api-production-a7ccbdfc.up.railway.app/health
docker compose ps
git log --oneline -9
uv run --locked pytest -q -m 'not integration and not live'
```

Use the actual seeded production evidence when the cache already exists.
To show a fresh live miss at recording time, use a fresh policy pair below or a recording-specific namespace. Fresh generation uses the existing model-call budget.

1. Original production pair, recorded in the Phase 4 evidence. Seed **Can you explain the company password reset procedure?** with bypass cleared. The production MISS returned 354 input and 112 output tokens.
2. Send **Could you explain the company password reset procedure?** with bypass cleared. The verified production HIT had similarity 0.99787902832031 and saved an estimated 466 tokens. Repeat it for a warm vector hit and a four-span waterfall.
3. If that pair is already cached, a separate eligible pair is **Can you explain the staging Kubernetes access procedure?** followed by **Could you explain the staging Kubernetes access procedure?** The pair scored 0.98831522 in prior MiniLM evaluation. Display the current result and similarity measured by production.
4. Check **Force Cache Bypass** and resend the paraphrase. Show the BYPASS badge with fresh provider usage. Clear the checkbox.
5. Send **Use the incident_status tool to check incident INC-1042.** Show **Simulated enterprise system**, BYPASS, Tool Execution, and two LLM Generation observations.
6. Open the genuine **Inspect trace** link and show the corresponding production root and child observations as an authorized Langfuse project member. Keep project credentials and variable values off screen.

For the exact captured timings and counts, open [production HTTPS verification](../evidence/railway_production_verification.ndjson), [OTLP receipts](../evidence/railway_langfuse_otlp_receipts.json), and [trial credit](../evidence/railway_final_trial_credit.json). The supplied Langfuse screenshots show the earlier local app’s Cloud traces. Their provenance and verification are in [the visual evidence notes](../evidence/langfuse_visual_verification.txt).

The no-generation production health checks can be repeated with the following command. Use the `--live` flag only with a fresh cache namespace and budget for a real miss, a force refresh, and a tool loop.

```bash
uv run --locked python -m scripts.verify_railway_production https://opspulse-api-production-a7ccbdfc.up.railway.app
```

## Manual screenshots still required

1. `04_railway_production_services.png` — Railway project and production environment with both successful services.
2. `05_railway_private_redis_network.png` — private Redis DNS, mounted volume, and absence of Redis public domain or TCP proxy.
3. `06_production_https_health.png` — actual HTTPS URL and healthy response.
4. `07_production_cache_miss.png` and `08_production_semantic_hit.png` — measured usage on the miss and cosine similarity and timings on the hit.
5. `09_production_force_bypass.png` and `10_production_tool_execution.png` — real bypass and labeled simulated incident with its tool-loop waterfall.
6. `11_production_langfuse_trace.png` — a stored production trace opened through the cockpit by a project member. The exporter acceptance log is already on record.
7. `12_railway_trial_usage.png` — usage and remaining trial credit, with billing identifiers and unrelated account details outside the capture.

Do not open access-token, environment-variable or billing credentials panels during screenshots or recording. The repository report is [OpsPulse_Final_Cloud_Audit.txt](OpsPulse_Final_Cloud_Audit.txt).
