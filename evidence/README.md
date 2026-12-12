# OpsPulse evidence index

## Screenshots

All nine files were supplied by the user. Each matched its Desktop source byte for byte before review. The checks covered PNG integrity, OCR and rendered content, with a comparison against known credential values performed in memory. Opaque pixel masks cover the areas documented below. Pixel comparison verified that the content outside those areas is identical to the originals. The Desktop sources were preserved.

The source paths are on the Desktop under the filename pattern `Screenshot 2026-12-11 at HH.MM.SS.png`.

| Evidence | Desktop time | What it shows | Redaction |
| --- | --- | --- | --- |
| [01 · Langfuse tracing overview](01_langfuse_tracing_overview.png) | 11.37.40 | Stored Cloud observations from the local application, including the cache, embeddings, Redis, generation and tools | Account labels and profile icon |
| [02 · Langfuse trace hierarchy](02_langfuse_trace_hierarchy.png) | 11.41.54 | Local tool-loop trace with nested observations and duration | Account labels and profile icon |
| [03 · Langfuse generation metadata](03_langfuse_generation_metadata.png) | 11.43.10 | Model, SDK and invocation metadata for the same local trace | Account labels and profile icon |
| [04 · Railway production services](04_railway_production_services.png) | 12.30.02 | OpsPulse production with the API and Redis services online | Dashboard project route and profile icons |
| [05 · Railway private Redis](05_railway_private_redis.png) | 12.31.11 | Redis private DNS and networking configuration. Verify the absence of public access with the saved domain and proxy listings. | Dashboard profile icon |
| [06 · Production HTTPS health](06_production_https_health.png) | 12.32.35 | Public health URL and ready flags for Redis, vector index, embeddings, generation configuration and trace project resolution | Browser profile icon |
| [11 · Stored production Langfuse trace](11_production_langfuse_trace.png) | 12.44.39 | Agent Request and child observations for the production benchmark scenario `first-seen vector 4` | Account labels and profile icon |
| [12 · Railway trial usage](12_railway_trial_usage.png) | 12.41.58 | Trial and credit view at capture time | None |
| [13 · Langfuse tracing overview after production verification](13_langfuse_production_overview.png) | 12.44.09 | Stored observations in the shared Langfuse project under environment `default` | Account labels and profile icon |

The earliest checked-in copies of 01–03 remain in the historical commits. Their account UI details are masked in the current tree. The history is preserved, and the publication recommendation is a private repository.

Capture the next four screenshots during the same recording take. The [recording reference](../audit/OpsPulse_Recording_Reference.txt) has the exact prompts and fallback.

| Pending | Capture |
| --- | --- |
| `07_production_cache_miss.png` | Staging access MISS and fresh token counts |
| `08_production_semantic_hit.png` | Staging paraphrase HIT with similarity at least 0.95 |
| `09_production_force_bypass.png` | Password reset with the force-bypass checkbox on and fresh counts. Use saved forced-refresh evidence if the budget precludes a new call. |
| `10_production_tool_execution.png` | Simulated INC-1042 result and tool observation |

## Verification records

| Artifact | Result |
| --- | --- |
| [Final offline regressions](pytest_submission_offline.txt) | 43 passed, 8 deselected, one deprecation warning |
| [Prior Redis Stack and MiniLM tests](pytest_phase4_redis_integration.txt) | Seven real integration tests passed |
| [Prior live provider test](pytest_live_openai_langfuse.txt) | Earlier local live scenarios completed. Automated Cloud read-back failed with HTTP 403. |
| [Production verification](railway_production_verification.ndjson) | Cold MISS, paraphrase HIT, force BYPASS, simulated incident, warm and first-seen latencies |
| [Production span check](railway_production_span_verification.json) and [OTLP receipts](railway_langfuse_otlp_receipts.json) | 18 request traces, four provider spans, one tool span, successful hierarchy and duration verification, and 18 accepted deliveries |
| [Production browser checks](railway_production_browser.txt) | Four Chromium checks including responsive layout and inert model markup |
| [Local Langfuse visual review](langfuse_visual_verification.txt) | Earlier user review of 254 observations and a 3.23 s multi-step trace |
| [HTTPS health](railway_final_https_health.json), [Redis domains](railway_redis_public_domains.json) and [Redis TCP proxies](railway_redis_tcp_proxies.json) | HTTP health, blocked unauthenticated calls, and empty public Redis listings |
| [Trial credit snapshot](railway_final_trial_credit.json) and [API CPU gauge](railway_api_cpu_limit_gauge.json) | Recorded usage and runtime CPU reading. CPU cap enforcement remains unverified. |
| [Submission credential audit](submission_security_scan.txt) | Full history and working-tree scan summary, with no private credential matches |
| [Submission ignore checks](submission_ignore_check.txt) | Git and scratch Docker context checks with 15 dummy credential paths |

The [project README](../README.md#evidence) links the earlier benchmarks, image checks and deployment records. The [submission audit](../audit/OpsPulse_Final_Submission_Audit.txt) records the rubric and publication preflight.
