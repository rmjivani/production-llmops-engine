from typing import Self

from pydantic import Field, HttpUrl, SecretStr, TypeAdapter, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_MODEL_SNAPSHOT = "gpt-4.1-mini-2025-04-14"
DEFAULT_PRICING = (0.40, 0.10, 1.60)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    openai_api_key: SecretStr | None = None
    openai_model: str = Field(default=DEFAULT_MODEL, pattern=r"^[a-zA-Z0-9_.:-]{1,100}$")
    openai_input_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    openai_cached_input_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    openai_output_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)

    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str | None = None
    langfuse_host: str | None = None
    langfuse_tracing_enabled: bool = True
    log_otlp_receipts: bool = False
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")
    semantic_cache_threshold: float = Field(default=0.95, ge=0.95, le=1)
    cache_namespace: str = Field(default="local", pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    embedding_model_dir: str | None = None

    public_mode: bool = False
    app_access_token: SecretStr | None = None
    chat_requests_per_minute: int = Field(default=30, ge=1, le=600)
    max_llm_calls_per_day: int = Field(default=120, ge=1, le=10_000)
    max_concurrent_chats: int = Field(default=4, ge=1, le=20)
    request_timeout_seconds: float = Field(default=25, ge=1, le=60)
    max_completion_tokens: int = Field(default=400, ge=64, le=1024)

    @model_validator(mode="after")
    def validate_configuration(self) -> Self:
        if self.langfuse_base_url or self.langfuse_host:
            region = TypeAdapter(HttpUrl).validate_python(self.langfuse_base_url or self.langfuse_host)
            if (region.scheme != "https" or region.username or region.password
                    or region.query or region.fragment or region.path not in ("", "/", None)):
                raise ValueError("Langfuse region must be an HTTPS origin")
        if self.public_mode and (
            not self.app_access_token or len(self.app_access_token.get_secret_value()) < 32
        ):
            raise ValueError("Public mode requires an access token of at least 32 characters")
        if self.public_mode and not self.openai_api_key:
            raise ValueError("Public mode requires OpenAI credentials")
        rates = self.configured_rates
        present = sum(rate is not None for rate in rates)
        if present not in (0, 3) or (not present and self.openai_model not in (
            DEFAULT_MODEL, DEFAULT_MODEL_SNAPSHOT
        )):
            raise ValueError("Set all three pricing rates for the selected model")
        if present and rates[1] > rates[0]:
            raise ValueError("Cached-input rate must be at most the ordinary input rate")
        return self

    @property
    def configured_rates(self) -> tuple:
        return (
            self.openai_input_usd_per_million,
            self.openai_cached_input_usd_per_million,
            self.openai_output_usd_per_million,
        )

    @property
    def rates(self) -> tuple[float, float, float]:
        return DEFAULT_PRICING if self.configured_rates[0] is None else self.configured_rates

    @property
    def generation_model(self) -> str:
        return DEFAULT_MODEL_SNAPSHOT if self.openai_model == DEFAULT_MODEL else self.openai_model

    @property
    def langfuse_url(self) -> str:
        return (self.langfuse_base_url or self.langfuse_host or "https://cloud.langfuse.com").rstrip("/")
