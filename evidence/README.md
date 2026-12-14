# OpsPulse evidence index

## Screenshots

The original Desktop captures were preserved. Repository copies use opaque pixel masks in the areas listed below. PNG decoding, OCR, rendered review and in-memory checks against configured credential values verified the recording copies. Pixel comparison verified that the recording copies match the sources outside the masks.

Desktop source filenames follow the pattern `Screenshot YYYY-MM-DD at HH.MM.SS.png`.

| Evidence | Desktop date and time | What it shows | Redaction |
| --- | --- | --- | --- |
| [01 · Langfuse tracing overview](01_langfuse_tracing_overview.png) | 2026-12-11 11.37.40 | Stored Cloud observations from the local application, including the cache, embeddings, Redis, generation and tools | Account labels and profile icon |
| [02 · Langfuse trace hierarchy](02_langfuse_trace_hierarchy.png) | 2026-12-11 11.41.54 | Local tool-loop trace with nested observations and duration | Account labels, profile icon and trace ID |
| [03 · Langfuse generation metadata](03_langfuse_generation_metadata.png) | 2026-12-11 11.43.10 | Model, SDK and invocation metadata for the same local trace | Account labels, profile icon, trace and session IDs, project key and service instance ID |
| [04 · Railway production services](04_railway_production_services.png) | 2026-12-11 12.30.02 | OpsPulse production with the API and Redis services online | Dashboard project route and profile icons |
| [05 · Railway private Redis](05_railway_private_redis.png) | 2026-12-11 12.31.11 | Redis private DNS and networking configuration. Verify the absence of public access with the saved domain and proxy listings. | Dashboard profile icon |
| [06 · Production HTTPS health](06_production_https_health.png) | 2026-12-11 12.32.35 | Public health URL and ready flags for Redis, vector index, embeddings, generation configuration and trace project resolution | Browser profile icon |
| [07 · Production incident tool execution](07_production_tool_execution.png) | 2026-12-13 15.00.55 | Simulated INC-1042 result and a waterfall with one tool execution between two model generations | Access-token field, trace ID and browser sharing controls |
| [08 · Production cache MISS](08_production_cache_miss.png) | 2026-12-13 15.03.54 | Staging Kubernetes access request with fresh generation, 354 input and 128 output tokens | Access-token field and trace ID |
| [09 · Production cache HIT](09_production_cache_hit.png) | 2026-12-13 15.06.16 | Paraphrase served by semantic search, with zero generation tokens and recorded token and cost savings | Access-token field and trace ID |
| [10 · Production forced bypass](10_production_force_bypass.png) | 2026-12-13 15.08.36 | Password-reset request with Force Cache Bypass selected and fresh generation | Access-token field and trace ID |
| [11 · Stored production Langfuse trace](11_production_langfuse_trace.png) | 2026-12-11 12.44.39 | Agent Request and child observations for the production benchmark scenario `first-seen vector 4` | Account labels, profile icon and trace ID |
| [12 · Railway trial usage](12_railway_trial_usage.png) | 2026-12-11 12.41.58 | Trial and credit view at capture time | None |
| [13 · Langfuse tracing overview after production verification](13_langfuse_production_overview.png) | 2026-12-11 12.44.09 | Stored observations in the shared Langfuse project under environment `default` | Account labels and profile icon |
| [14 · Langfuse cache MISS trace from the recording](14_langfuse_recording_cache_miss.png) | 2026-12-13 15.20.17 | Stored staging access request with embeddings, Redis vector search, generation and cache update | Account labels, profile icon and trace ID |
| [15 · Langfuse incident trace from the recording](15_langfuse_recording_incident_trace.png) | 2026-12-13 15.18.48 | Stored incident trace with the tool execution and both generations, and metadata for the second generation | Account labels, profile icon, trace and session IDs, project key and service instance ID |
| [16 · Railway status from recording day](16_railway_recording_status.png) | 2026-12-13 14.49.33 | OpsPulse production with 2/2 services online and trial balance of $4.80 with 28 days remaining | Account labels and profile icons |

Earlier commits retain account UI details from 01–03 and Langfuse identifiers from 02, 03 and 11. The current copies mask those details.

## December 13 production recording

The timings are the cockpit's **Backend latency** readings from the recording. Langfuse shows its own trace durations in 14 and 15. The estimated generation cost saved applies to the single cache HIT.

| Measurement | Recorded value |
| --- | --- |
| Cache MISS | 3.72 seconds |
| Cache HIT | 424.54 milliseconds |
| Cosine similarity | 0.99852 |
| Tokens saved | 482 |
| Estimated generation cost saved | $0.000346 |
| Forced bypass | 2.39 seconds |
| Incident tool execution | 7.35 seconds for the full incident request |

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
