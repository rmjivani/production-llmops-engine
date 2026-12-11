FROM ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f AS uv
FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS builder

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/opspulse
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
    HF_HOME=/opt/opspulse-models HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev
COPY src/cache/embedding.py src/cache/embedding.py
RUN .venv/bin/python -m src.cache.embedding

FROM builder AS qa
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked
COPY src ./src
COPY tests ./tests
ENV HF_HUB_OFFLINE=1
CMD [".venv/bin/python", "-m", "pytest", "-vv", "-m", "integration"]

FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS runtime
RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --no-create-home --home-dir /tmp --shell /usr/sbin/nologin appuser
WORKDIR /srv/opspulse
COPY --from=builder /srv/opspulse/.venv ./.venv
COPY --from=builder /opt/opspulse-models /opt/opspulse-models
COPY src ./src
ENV PATH="/srv/opspulse/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/opt/opspulse-models HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=45s --retries=4 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/health', timeout=3).close()"]
CMD ["sh", "-c", "exec uvicorn src.app:app --host 0.0.0.0 --port \"${PORT:-8000}\" --timeout-keep-alive 5 --timeout-graceful-shutdown 30 --limit-concurrency 64 --no-access-log"]
