# Initial OpsPulse implementation prompt

The initial request is reproduced below with the chat's line-continuation and HTML space escapes rendered as ordinary line breaks and spaces.

```text
You are a Principal AI Platform and LLMOps Infrastructure
Engineer building OpsPulse for AD331.

PROJECT
Name: OpsPulse
Repository: production-llmops-engine
Location: ~/Documents/AD331/production-llmops-engine
Purpose: Enterprise IT Operations Assistant with production
semantic caching, distributed tracing and an operations cockpit.

EXECUTION POLICY

Execute autonomously through all phases below.
Do not stop after each phase to ask for approval.
Resolve ordinary implementation, dependency, Docker,
testing and integration errors independently.

Only stop for:
- Missing or invalid credentials.
- Authentication requiring human interaction.
- Destructive or irreversible operations.
- Paid cloud resource provisioning.
- GitHub remote publication.
- A critical blocker you cannot safely resolve.

Do not provision cloud resources yet.
Do not modify unrelated projects.
Do not expose, print, commit or copy secret values.
Do not fabricate test results, benchmarks, audit findings,
trace IDs, screenshots or deployment URLs.

PHASE A: ENVIRONMENT AND BASELINE

1. Inspect the existing repository and environment.
2. Verify Docker, Docker Compose, Git and uv.
3. Validate required .env variable names and presence
   without printing values.
4. Support LANGFUSE_BASE_URL and LANGFUSE_HOST.
   Prefer the actual region URL supplied in .env.
5. Preserve the existing .env file and permissions.
6. Use Python 3.11 and uv with a committed lockfile.
7. Verify .gitignore and .dockerignore protect secrets.
8. Establish the required modular project structure:

   Dockerfile
   docker-compose.yml
   pyproject.toml
   uv.lock
   .env.example
   .gitignore
   .dockerignore
   README.md
   ai_prompt_log.md
   src/__init__.py
   src/config.py
   src/cache/__init__.py
   src/cache/semantic_cache.py
   src/telemetry/__init__.py
   src/telemetry/tracing.py
   src/agent/__init__.py
   src/agent/backend.py
   src/agent/tools.py
   src/main.py
   src/app.py
   tests/__init__.py
   tests/test_semantic_cache.py
   tests/test_tracing.py
   tests/test_health_e2e.py
   evidence/
   audit/

9. Record this complete initial prompt in ai_prompt_log.md.
10. Generate a genuine initial AI implementation.
11. Preserve that implementation in Git before remediation.
12. Record its commit hash and preserve relevant initial
    code excerpts in the audit documentation.

Do not deliberately introduce vulnerabilities to manufacture
audit findings.

PHASE B: SEMANTIC CACHE

Implement actual Redis vector similarity search using
Redis Stack with RediSearch enabled.

Requirements:
- HNSW vector index.
- FLOAT32 embeddings.
- COSINE distance metric.
- Local sentence-transformer embeddings to avoid paid
  embedding calls and reduce cache-hit latency.
- Start by evaluating all-MiniLM-L6-v2.
- Preload and warm the embedding model.
- Correct embedding dimensionality.
- Explicit HNSW M and efConstruction configuration.
- KNN nearest-neighbor search.
- Similarity = 1 - cosine distance.
- Minimum cosine similarity threshold: 0.95.
- Maximum accepted cosine distance: 0.05.
- 24-hour TTL.
- Cache metadata including original query, response,
  similarity, token savings, original generation latency,
  model and estimated original generation cost.
- Cache namespace/version isolation.
- Safe handling of concurrent index initialization.
- Graceful cache failure handling.
- No silent fallback to a fake Redis implementation.

Implement strict cache eligibility safeguards:
- Force refresh bypass.
- Dynamic or time-dependent queries.
- Personalized or session-dependent queries.
- PII-containing queries.
- Tool-dependent responses.
- Negation and materially different intent.
- Prompt/model/policy version changes.

Prevent both cache reads and writes for unsafe queries.
Use conservative eligibility rules.

Benchmark real paraphrase pairs using actual embeddings.
Identify natural, demonstrably equivalent queries achieving
the required 0.95 threshold.

Do not lower the threshold to manufacture a passing result.
Do not use mocked embeddings as live demonstration evidence.
Do not claim zero possible collisions from limited testing.

Measure separately:
- Embedding computation latency.
- Redis vector lookup latency.
- Complete backend request latency.

Targets:
- Redis lookup below 20 ms.
- Complete warm cache-hit backend response below 25 ms.

Report actual measured performance even if targets are missed.

PHASE C: AGENT BACKEND

Build a FastAPI enterprise IT operations assistant.

Use GPT-4.1-mini as the default configurable generation model.

Implement realistic synthetic enterprise IT policies and
mock operational tools, including examples such as:
- Password reset procedures.
- Staging Kubernetes access procedures.
- VPN configuration.
- Incident status lookup.
- Service health lookup.

Use actual OpenAI generation and function calling where
appropriate. Mock operational tools must be clearly labeled
as simulated enterprise systems.

Required endpoints:
- POST /api/chat
- GET /health
- GET /metrics
- GET / serving the operations cockpit.

POST /api/chat must accept:
- message
- session_id
- force_refresh

Responses must include:
- Generated or cached response.
- Cache status: HIT, MISS or BYPASS.
- Similarity score when applicable.
- Actual measured latency.
- Prompt and completion token counts.
- Estimated generation cost.
- Tokens saved.
- Estimated cost and latency savings.
- Trace ID.
- Exact observability trace URL.
- Actual execution span timing data.

Implement bounded input validation, request timeouts,
bounded tool iterations and safe error handling.

Prevent secret leakage in errors, logs and telemetry.

PHASE D: DISTRIBUTED TRACING

Use the installed supported Langfuse SDK version and its
current documented APIs.

Do not blindly use deprecated Langfuse v2 APIs.

Integrate real Langfuse Cloud telemetry with correctly
propagated OpenTelemetry context.

Required hierarchy:
- Root agent request trace.
- Semantic Cache Lookup span.
- Embedding Generation span.
- Redis Vector Search span.
- LLM Generation observation on cache misses.
- Tool Execution span when tools execute.
- Cache Update span when applicable.

Capture:
- Session ID.
- Sanitized input and output.
- Cache hit/miss/bypass metadata.
- Model identifier.
- Prompt and completion token counts.
- Estimated USD generation cost.
- Span duration and error status.
- Correct parent-child relationships.

Record each LLM invocation separately when a tool loop
requires multiple model calls.

Ensure context propagation across asynchronous operations.
Avoid detached spans and duplicate instrumentation.

Use background telemetry export where supported.
Do not synchronously flush telemetry on every request
if that unnecessarily increases cache-hit latency.
Ensure clean shutdown and explicit verification flush.

Use real model usage metadata.
Document the source and assumptions of model pricing.
Distinguish measured token usage from estimated dollar cost.

Verify real traces are exported to the configured project.
Generate trace links using the actual project/trace identity.
Never invent a dashboard URL.

PHASE E: WEB INTERFACE

Build a professional, lightweight FastAPI-served
HTML/CSS/JavaScript operations cockpit.

Use a clean, restrained enterprise dashboard design.
Avoid unnecessary frontend frameworks and dependencies.

Include:
- OpsPulse branding.
- Interactive chat input.
- Force Cache Bypass checkbox.
- Clear CACHE HIT, CACHE MISS and CACHE BYPASS badges.
- Actual cosine similarity score.
- Measured response latency.
- Token usage.
- Estimated API cost.
- Total queries processed.
- Cache hit rate.
- Cumulative estimated latency saved.
- Cumulative estimated API dollars saved.
- Direct trace inspection link.
- Embedded waterfall visualization based on actual spans.
- Responsive layout.
- Loading and error states.
- Suggested demonstration queries.

Use safe text rendering to prevent XSS.
Do not render untrusted model output as executable HTML.

Counters must reflect real processed requests, not
hardcoded demonstration values.

Use consistent metric definitions and document them.

PHASE F: TECHNICAL AUDIT AND REMEDIATION

Audit the preserved initial AI implementation against:

1. Cosine distance versus similarity inversion.
2. Incorrect async trace context propagation.
3. Dynamic/personalized cache pollution.
4. Tool-dependent cache contamination.
5. Docker root-user execution.
6. Secret inclusion in Docker build layers.
7. Cache collision and namespace risks.
8. Incorrect cost attribution.
9. Input validation and error handling.
10. Unsafe public deployment defaults.

Identify at least two genuine technical deficiencies
or operational anti-patterns if present.

For every actual finding document:
- Initial code and commit reference.
- Specific technical problem.
- Risk and consequences.
- Corrected code.
- Before-and-after diff.
- Relevant verification test.

Do not invent defects if the baseline already handles
a requirement correctly. Document verified safeguards
separately from actual findings.

Preserve meaningful Git commits separating baseline,
audit remediation, testing and final documentation.

PHASE G: AUTOMATED QA

Create and execute the required pytest suite.

Mandatory tests:
1. Exact-match cache hit with similarity above 0.99.
2. Semantic paraphrase cache hit at similarity >= 0.95.
3. Dissimilar query miss with similarity below 0.80
   for an empirically selected unrelated test pair.
4. Force-refresh bypass with fresh generation.
5. Root/child trace context integrity with valid token
   counts and non-zero span durations.
6. Health endpoint HTTP 200 with Redis connectivity.

Add regression tests for:
- Threshold boundary behavior.
- Distance-to-similarity conversion.
- Dynamic query bypass.
- Personalized query bypass.
- Tool-dependent query bypass.
- Negation/intent collision safeguards.
- Cache TTL.
- Redis failure handling.
- Input validation.
- Token and cost calculation.
- Trace URL correctness.
- Secret-safe errors.

Separate deterministic unit tests from live integration
tests. Clearly identify mocks.

Execute real Redis integration tests.
Execute real embedding benchmarks.
Execute a small bounded number of real OpenAI calls.
Verify live Langfuse trace export.

Preserve complete pytest output and benchmark results
under evidence/ using descriptive filenames.

PHASE H: CONTAINERIZATION

Implement a multi-stage Dockerfile using uv.

Requirements:
- Non-root appuser.
- Reproducible dependency installation.
- No embedded secrets.
- Appropriate .dockerignore.
- Runtime environment variable injection.
- Preloaded embedding model where practical.
- Health checks.
- Correct signal handling.

Docker Compose must orchestrate:
- FastAPI application.
- Redis Stack with RediSearch enabled.
- Persistent Redis volume.
- Internal service networking.
- Service health dependencies.
- Langfuse Cloud telemetry export.

Use an available local application port, preferably 8020,
to avoid conflicts with previous AD331 applications.
The internal container port may remain 8000.

Do not expose Redis publicly.
Avoid privileged containers.
Do not delete unrelated Docker resources.

Run:
- docker compose config --quiet
- docker compose up --build -d
- docker compose ps
- Actual HTTP health checks.
- Local API integration tests.
- Container user verification.
- Container secret-exclusion verification.

Fix failures and rerun relevant checks.

PHASE I: DOCUMENTATION

Create a comprehensive README.md including:
- Project overview.
- Actual system architecture.
- Mermaid architecture flowchart.
- Cloud load balancer and container architecture.
- Cache hit/miss request lifecycle.
- Asynchronous telemetry export.
- HNSW parameters and embedding dimensionality.
- Cosine distance and similarity mathematics.
- Cache eligibility and TTL.
- Multi-stage Docker and non-root permissions.
- Complete environment variable reference table.
- Local execution commands.
- pytest commands.
- Cloud deployment instructions.
- Security considerations.
- Actual benchmark and test results.
- AI audit summary.
- Known limitations.
- Evidence index.

Create a complete .env.example with placeholders only.

Prepare cloud deployment configuration suitable for
Railway or another compatible container platform.

Ensure the proposed Redis service actually supports
RediSearch vector indexing. Do not assume ordinary
managed Redis supports vector search.

Prepare secure public deployment safeguards including
rate limiting, request bounds and cost controls.
Do not create paid services or deploy publicly yet.

Do not claim cloud deployment is complete.

PHASE J: FINAL LOCAL VERIFICATION

Execute all relevant tests and verify:
- Actual Docker health.
- Actual Redis vector search.
- Real cache miss.
- Real semantic paraphrase cache hit.
- Force cache bypass.
- Tool execution.
- Live Langfuse trace export.
- UI functionality.
- Git status.
- Secret exclusion.
- Documentation completeness.

Perform a final rubric audit against:
- Semantic caching: 20 points.
- Distributed tracing: 20 points.
- Containerization/cloud deployment: 20 points.
- AI prompt audit: 15 points.
- QA and system health: 10 points.
- UI/video demonstration: 15 points.

Mark requirements PASS, PARTIAL, PENDING or FAIL based
only on actual evidence.

Cloud deployment and video must remain PENDING.

PHASE K: CONSOLIDATED HANDOFF

Create:
audit/OpsPulse_Final_Local_Audit.txt

Also copy this report to:
~/Desktop/OpsPulse_Final_Local_Audit.txt

Include:
- Repository path.
- Git commit hashes.
- Local application URL.
- Docker service status.
- Test counts and results.
- Real benchmark results.
- Verified paraphrase demonstration queries.
- Live trace export verification.
- Genuine audit findings.
- Rubric-by-rubric status.
- Remaining blockers.
- Exact cloud deployment prerequisites.
- Estimated hosting requirements.
- Required manual screenshots for the next phase.
- Recommended next action.

Create a preliminary recording reference with exact file
paths, line numbers, commands and demonstration queries.

Do not create fabricated screenshots.
Do not move or delete existing Desktop screenshots.
Do not publish the repository remotely yet.
Do not close the running local application.

Continue autonomously until all local work is complete
or a critical blocker requires human intervention.

At completion, print a concise summary and the exact
path to the final local audit report.
```

## Phase 4 — Railway cloud deployment and production verification

The follow-up request authorized trial-credit-only deployment to the linked production environment of `tender-gratitude`, with rename to `OpsPulse` when supported. It authorized exactly two services, private Redis Stack and a public HTTPS cockpit backed by the same non-root API. It explicitly reserved paid upgrades, charges beyond trial credit, external Git publication, and video recording. The local Docker application was to remain running.

The user supplied three existing screenshots and a manual Langfuse review of the local app’s Cloud traces. The runtime key retained its write-scoped permissions and the earlier automated Observations API 403 was preserved. The visual evidence and its provenance are recorded in [evidence/langfuse_visual_verification.txt](evidence/langfuse_visual_verification.txt).

The authenticated Railway preflight found an active $5 trial, zero starting spend, no payment method, and no paid usage subscription. The project was renamed in place. Redis was configured with authentication, a private network endpoint, a 500 MB volume at `/data`, and trial-sized resource limits. Railway rejected native EXEC healthchecks without its Liveness Checks feature flag. The Redis entrypoint now records an authenticated PING and FT._LIST readiness result without exposing another port. The initial staged Redis upload returned an HTTP 500. The repository-relative upload succeeded, and the retry already in progress rolled forward on the same service.

The API retained the existing Docker and uv lockfile, with a build fix for Railway’s cache-mount validation. Railway rejected the baseline mount syntax because it lacked a cache ID. Removing the optional uv cache mounts retained a locked dependency install without a service-specific Dockerfile. Deployment reads the existing provider settings over standard input during configuration and uses Railway references for its private Redis address and password. The optional OTLP receipt logger records only response status, rejected-span count and trace IDs, allowing production delivery checks without increasing the runtime key’s permissions.

The final outcomes, resource usage, and any outstanding verification are recorded in [audit/OpsPulse_Final_Cloud_Audit.txt](audit/OpsPulse_Final_Cloud_Audit.txt).

## Step 5I — Submission preparation

The final request authorized evidence review and local documentation, an offline regression run, a local commit, and GitHub publication preflight. Production model calls, embedding requests, cache and budget resets, Railway changes, remote publication, and video recording were reserved. After the interruption, the completed credential scan, publication preflight and offline test run were retained.

Nine supplied screenshots were matched to their Desktop originals and reviewed. The submission copies mask account and dashboard identifiers, with outside-mask pixel verification and per-file provenance in [the evidence index](evidence/README.md). The original captures remain on the Desktop. Screenshots 07–10 are deferred to the same take as the video.

Production delivery verification found 18 accepted OTLP request traces. The user visually verified stored Cloud observations. A screenshot trace was matched to a recorded production benchmark request. The ingestion-only runtime key still returns HTTP 403 for automated stored-observation read-back. The dashboard label is `default`, so production attribution uses matching trace records and deployment timestamps.

The offline suite passed 43 tests. Seven Redis/MiniLM integration tests and one live provider/read-back test were deselected. The final documentation records the measured production latency, the unverified runtime CPU cap, trial expiry and the estimated provider-call allowance. The readiness check recommends a private GitHub repository and leaves publication, recording and the remaining captures for approval or manual submission. See the [submission audit](audit/OpsPulse_Final_Submission_Audit.txt) and [recording reference](audit/OpsPulse_Recording_Reference.txt).
