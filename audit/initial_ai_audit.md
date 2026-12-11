# OpsPulse initial AI implementation audit

The initial request is preserved in [ai_prompt_log.md](../ai_prompt_log.md). The initial implementation was committed at `ebc00e6273150bff3c83e891d47b1245bce2fe2b` before remediation. Its three initial smoke tests passed. The audit compared that actual version with commits `03d2bbb0ab2ba3e7c38911a004ac13c2052db16a` and `23837d2efcf53260a2aab7a648adca1ea27d62b7`. The excerpts below are shortened around the relevant changes.

## Findings and remediation

### 1. The SDK trace URL was discarded

Initial location `ebc00e6:src/telemetry/tracing.py:102`. Langfuse 5.3.0 returns a project URL with a plural `/traces/` path. The initial implementation tested for a singular path and therefore suppressed actual URLs even when project authentication worked. The cockpit lost trace navigation and health incorrectly reported that the project was unresolved.

Corrected in `03d2bbb`. The startup probe primes the SDK’s project cache. Request formatting delegates to the SDK, with no assumed route shape.

```diff
- url = await asyncio.to_thread(self.client.get_trace_url, trace_id=probe_id)
- if url and url.endswith(f"/trace/{probe_id}"):
-     self.trace_url_template = url.removesuffix(probe_id)
- return f"{self.trace_url_template}{trace_id}" if self.trace_url_template and trace_id else None
+ url = await asyncio.to_thread(self.client.get_trace_url, trace_id="0" * 32)
+ self.project_resolved = bool(url)
+ if self.project_resolved and trace_id:
+     return self.client.get_trace_url(trace_id=trace_id)
+ return None
```

Verification passed in `test_trace_link_delegates_to_sdk_and_works_with_plural_path`. The real cockpit link matched the response, and the API’s live test compared SDK-generated URLs before the Cloud read permission failure. [Unit and SDK results](../evidence/pytest_deterministic.txt) · [Browser checks](../evidence/browser_cockpit_verification.txt)

### 2. An existing cache index was trusted without schema verification

Initial location `ebc00e6:src/cache/semantic_cache.py:54`. Tolerating Redis’s “index already exists” response correctly handled concurrent starts. An incompatible pre-existing index would also pass startup. For example, L2 scores would then be treated as cosine distances, which could yield incorrect ranking, acceptance, or readiness.

Corrected in `03d2bbb`. Initialization verifies the index type, prefix, intent field, and vector algorithm, dimension, metric, and build parameters. Readiness also verifies an already initialized index. A schema mismatch disables caching until recovery and reports degraded health.

```diff
  except ResponseError as exc:
      if str(exc).lower() != "index already exists":
          raise
+ await self.verify_index()
  self.ready = True
```

`test_existing_incompatible_schema_is_rejected` created a real L2 index and verified rejection. `test_concurrent_index_creation_is_idempotent` verified that multiple initializers adopt the correct shared index. [Redis integration results](../evidence/pytest_redis_stack_integration.txt)

### 3. Public rate limits reset per worker and there was no provider-call budget

Initial locations `ebc00e6:src/main.py:67`, `ebc00e6:src/main.py:197`, and `ebc00e6:src/agent/backend.py:82`. The baseline applied a per-process minute counter and bounded tool iterations. Multiple replicas or process restarts could each consume a full allowance, and a tool loop could make multiple paid calls per admitted request.

Corrected in `03d2bbb`. Public mode admits request slots through an atomic Redis counter and reserves a separate 24-hour provider-call slot for every generation, including each tool-loop invocation. Public requests fail closed if the counter cannot be checked. The private local app retains its per-process limiter.

```diff
- if app.state.slots.locked() or not app.state.limit.allow():
+ if app.state.slots.locked():
      raise HTTPException(429, "Request limit reached", ...)
+ if settings.public_mode:
+     allowed = await backend.budget.allow("chat", settings.chat_requests_per_minute, 60)
+ else:
+     allowed = app.state.limit.allow()
```

```diff
+ if self.settings.public_mode:
+     allowed = await self.budget.allow("llm", self.settings.max_llm_calls_per_day, 86_400)
+     if not allowed:
+         raise GenerationBudgetExceeded
  with trace.span("LLM Generation", "generation", ...):
```

`test_public_mode_auth_and_fail_closed` passed. `test_redis_quota_is_shared_and_expires` verified a shared limit under concurrent requests with real Redis. [Unit results](../evidence/pytest_deterministic.txt) · [Redis integration results](../evidence/pytest_redis_stack_integration.txt)

### 4. Simulation labeling depended on model compliance

Initial locations `ebc00e6:src/agent/policy.py:6` and `ebc00e6:src/agent/backend.py:120`. The fixture payload and system prompt identified the source as simulated. In the first live function call, the provider’s final answer described the incident without the simulation label. That could mislead an API caller viewing only the answer.

Corrected in `23837d2`. The application labels every answer produced after an executed tool call.

```diff
+ response = redact(answer.content, self.secrets)
+ if tool_count:
+     response = f"Simulated enterprise system\n\n{response}"
  return Generation(
-     redact(answer.content, self.secrets), result.model, total, cost,
+     response, result.model, total, cost,
      tool_count, choice.finish_reason == "stop",
  )
```

The SDK/tool-loop regression test now uses a provider fixture that omits the label. The final live tool scenario passed its labeling and two-model-observation checks. The initial pytest failure is preserved. [Initial live regression evidence](../evidence/pytest_live_initial_simulated_label_regression.txt) · [Final live results](../evidence/pytest_live_openai_langfuse.txt)

### 5. Repeated FP32 encoding dominated warm cache-hit latency

Initial locations `ebc00e6:src/cache/embedding.py:11` and `ebc00e6:src/agent/backend.py:161`. The baseline ran FP32 MiniLM inference for every eligible request. The real ARM64 Compose benchmark measured 130.48 ms backend p95 while Redis p95 was 1.13 ms. The backend missed its 25 ms target.

Corrected in `23837d2`. ARM64 uses the tested INT8 weight export. CPU embedding output remains FLOAT32. The dataset/model files are checksummed, the model artifact participates in cache identity, and a bounded memo holds embeddings for recently received eligible text.

```diff
- MODEL_FILE = "onnx/model.onnx"
+ MODEL_FILE = (
+     "onnx/model_qint8_arm64.onnx" if platform.machine().lower() in {"arm64", "aarch64"}
+     else "onnx/model.onnx"
+ )
```

```diff
- vector = await asyncio.to_thread(self.embedder.encode, message)
+ vector = self.embedding_vectors.get(message)
+ if vector is None:
+     vector = await asyncio.to_thread(self.embedder.encode, message)
+     self.embedding_vectors[message] = vector
```

`test_memoized_query_vectors_still_query_redis` verified that memo hits still execute vector search. The final warm backend p95 was 5.36 ms. First-seen inputs measured 48.00 ms p95 across five samples. [FP32 benchmark](../evidence/benchmark_fp32_uncached_embeddings.json) · [Final benchmark](../evidence/benchmark_warm_semantic_cache.json)

## Verified initial safeguards and audit coverage

| Audit area | Review result |
| --- | --- |
| Cosine distance vs. similarity | The baseline used `1 - d` and gated on maximum distance. Boundary and unrelated-pair tests passed. |
| Asynchronous context | The baseline used a current SDK observation, context-managed hierarchy and `asyncio.to_thread`. Tests verified root/child relationships, context cleanup, separate generations and non-zero durations. Finding 1 concerns URL formatting. |
| Dynamic and personalized cache pollution | The baseline used a full-match static-policy allowlist and rejected redacted input, with no cache reads or writes for unclassified or forced requests. Dynamic, personalized, PII and negative examples passed. |
| Tool-dependent cache entries | The baseline disabled tools for eligible static policy questions and gated cache writes on zero tool calls. Finding 4 concerns presentation of tool-derived text. |
| Docker user | The initial app image set `USER appuser`. Final runtime verification showed UID 10001. |
| Secrets in build layers | Root dotenv exclusions, explicit runtime COPY paths and runtime injection were present. Final exclusions also cover nested dotenv files. Value-free scans confirmed local Git history plus runtime and QA image layers. |
| Collision and namespace risks | Initial KNN used intent tags and the prompt/policy/model fingerprint. Finding 2 addresses pre-existing schema drift. The final fingerprint also includes the exact embedding artifact and uses the pinned default generation snapshot. Similarity is never treated as proof of equivalent intent. |
| Cost attribution | The baseline used provider-reported counts, subtracted cached prompt tokens from ordinary input pricing, and aggregated across tool-loop calls. A hit uses zero new provider tokens and historical estimates for savings. |
| Bounds and errors | The baseline bounded JSON bytes, message length, session format, request duration, output tokens and tool iterations. Validation and upstream errors returned generic messages. Tests confirmed no exception-body leak. |
| Public defaults | Loopback binding, private Redis, bearer authorization in public mode and a local concurrency cap were present. Finding 3 addresses replica-wide provider spending. Railway still requires explicit project and gateway configuration. |

The final test, network, and permission statuses are summarized in [OpsPulse_Final_Local_Audit.txt](OpsPulse_Final_Local_Audit.txt).
