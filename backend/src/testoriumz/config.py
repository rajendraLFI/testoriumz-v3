"""Settings, read from TZ_* environment variables and `.env` files."""

from decimal import Decimal
from typing import Literal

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

    # Sign-in and sessions (decision 0004).
    # One tenant per installation in V3; every user and project belongs to it.
    tenant_id: str = "default"
    # The address people use, e.g. https://tz.example.com. Secure cookies need https.
    public_url: str = ""
    session_days: int = 14
    login_max_failures: int = 10
    login_window_seconds: int = 15 * 60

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

    @property
    def secure_cookies(self) -> bool:
        """Cookies are `Secure` unless the app runs locally or in tests (0004, A5)."""
        return self.env not in ("local", "test")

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
