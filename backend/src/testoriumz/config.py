"""Settings, read from TZ_* environment variables and `.env` files."""

from decimal import Decimal
from typing import Literal, Self

import pydantic
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Env = Literal["local", "test", "staging", "production"]
Tier = Literal["fast", "reasoning", "validator", "embedding"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TZ_",
        # The repo-root .env first, then backend/.env, which wins.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        protected_namespaces=(),
    )

    env: Env = "local"
    log_level: str = "INFO"

    # V0 only: a fixed admin context with no login, for trying the stack before V1.
    # V1 (Task 1.4) replaces it with real sessions. Refused outside local and test.
    dev_auth: bool = False

    database_url: str = "postgresql+asyncpg://tzv3@127.0.0.1:5432/tzv3"
    redis_url: str = "redis://127.0.0.1:6379/0"

    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str = "tzv3"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None

    gemini_api_key: SecretStr | None = None
    model_fast: str = ""
    model_reasoning: str = ""
    model_validator: str = ""
    model_embedding: str = ""
    llm_answer_cache: bool = True
    llm_answer_cache_ttl_seconds: int = 7 * 24 * 3600
    llm_timeout_seconds: float = 120.0
    llm_max_attempts: int = 4
    llm_requests_per_minute: int = 60
    # Model name -> (price per million input tokens, per million output tokens).
    llm_prices_per_million: dict[str, tuple[Decimal, Decimal]] = {}
    run_token_budget: int = 200_000

    job_heartbeat_timeout_seconds: int = 120
    job_heartbeat_interval_seconds: float = 15.0
    sse_poll_seconds: float = 1.0

    credential_key: SecretStr | None = None
    audit_key: SecretStr | None = None

    @pydantic.model_validator(mode="after")
    def _dev_auth_only_locally(self) -> Self:
        if self.dev_auth and self.env not in ("local", "test"):
            raise ValueError("TZ_DEV_AUTH is only allowed when TZ_ENV is local or test")
        return self

    def model_for(self, tier: Tier) -> str:
        name = {
            "fast": self.model_fast,
            "reasoning": self.model_reasoning,
            "validator": self.model_validator,
            "embedding": self.model_embedding,
        }[tier]
        if not name:
            raise ValueError(f"TZ_MODEL_{tier.upper()} is not set")
        return name
