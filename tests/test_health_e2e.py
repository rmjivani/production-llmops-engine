from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis import Redis

from src.agent.backend import namespace
from src.config import Settings
from src.main import ChatInput, create_app
from tests.conftest import PASSWORD

LOCAL = "http://127.0.0.1"


@pytest.mark.parametrize("payload", [
    {"message": "", "session_id": "test"},
    {"message": "a" * 1201, "session_id": "test"},
    {"message": "query", "session_id": "a" * 65},
    {"message": "query", "session_id": "user@example.invalid"},
    {"message": "query", "session_id": "test", "force_refresh": "true"},
    {"message": "query", "session_id": "test", "unknown": True},
    {"message": "bad\x00text", "session_id": "test"},
])
def test_input_validation(payload):
    with pytest.raises(ValidationError):
        ChatInput.model_validate(payload)


@pytest.fixture
def local_app():
    settings = Settings(
        _env_file=None, redis_url="redis://127.0.0.1:1/0",
        langfuse_tracing_enabled=False, openai_api_key=None,
    )
    with TestClient(create_app(settings, lambda _: None), base_url=LOCAL) as client:
        yield client


def test_http_input_errors_are_bounded_and_secret_safe(local_app):
    invalid = {"message": "needle-protected", "session_id": "invalid$"}
    reply = local_app.post("/api/chat", json=invalid)
    assert reply.status_code == 422
    assert "needle-protected" not in reply.text
    assert local_app.post("/api/chat", content="x").status_code == 415
    oversized = local_app.post("/api/chat", content="x" * 9000, headers={"Content-Type": "application/json"})
    assert oversized.status_code == 413


def test_upstream_error_never_echoes_provider_exception(local_app, monkeypatch):
    async def broken(**kwargs):
        raise RuntimeError("credential-marker-never-echo")
    monkeypatch.setattr(local_app.app.state.backend, "chat", broken)
    result = local_app.post("/api/chat", json={"message": PASSWORD, "session_id": "qa"})
    assert result.status_code == 500
    assert "credential-marker-never-echo" not in result.text
    assert local_app.get("/metrics").json()["total_queries"] == 0


def test_cockpit_assets_and_local_host_protection(local_app):
    response = local_app.get("/")
    assert response.status_code == 200
    assert "OpsPulse" in response.text
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    script = local_app.get("/static/app.js").text
    assert ".textContent" in script and ".innerHTML" not in script
    assert local_app.get("/metrics", headers={"Host": "untrusted.example.invalid"}).status_code == 403


def test_public_mode_requires_strong_token():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, public_mode=True, app_access_token="too-short")


def test_public_mode_auth_and_fail_closed():
    settings = Settings(
        _env_file=None, redis_url="redis://127.0.0.1:1/0", langfuse_tracing_enabled=False,
        public_mode=True, app_access_token="unit-token-1234567890-1234567890", openai_api_key="mock",
    )
    with TestClient(create_app(settings, lambda _: None), base_url=LOCAL) as client:
        assert client.post("/api/chat", json={"message": PASSWORD, "session_id": "qa"}).status_code == 401
        assert client.get("/metrics").status_code == 401
        header = {"Authorization": f"Bearer {settings.app_access_token.get_secret_value()}"}
        assert client.post("/api/chat", json={"message": PASSWORD, "session_id": "qa"},
                           headers=header).status_code == 503


@pytest.mark.integration
def test_health_200_reports_real_redis_and_vectors(integration_url):
    settings = Settings(
        _env_file=None, redis_url=integration_url, cache_namespace=f"qa-{uuid4().hex}",
        langfuse_tracing_enabled=False, openai_api_key=None,
    )
    try:
        with TestClient(create_app(settings), base_url=LOCAL) as client:
            result = client.get("/health")
            assert result.status_code == 200
            assert result.json() == {
                "status": "ok", "redis": True, "vector_index": True, "embedding": True,
                "generation_configured": False, "trace_project_resolved": False,
            }
    finally:
        with Redis.from_url(integration_url) as redis:
            index = f"opspulse:{namespace(settings)}:idx"
            if index.encode() in redis.execute_command("FT._LIST"):
                redis.execute_command("FT.DROPINDEX", index, "DD")
