"""Settings, read from TZ_* environment variables and `.env` files."""

from decimal import Decimal
from typing import Literal, Self

import pydantic
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from testoriumz.modules.documents.filetypes import ALL_TYPES
from testoriumz.platform.capabilities import ROLES

Env = Literal["local", "test", "staging", "production"]
Tier = Literal["fast", "reasoning", "validator", "embedding"]

# The label each role shows on screen when TZ_ROLE_LABELS does not name it (0004, A8).
DEFAULT_ROLE_LABELS: dict[str, str] = {
    "admin": "Admin",
    "BA": "Business analyst",
    "tester": "Tester",
    "user": "Viewer",
}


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
    # Display text for each role (decision 0004, A8): configuration, not code. As JSON,
    # naming only the roles it changes, e.g. TZ_ROLE_LABELS={"BA": "Test lead"}.
    role_labels: dict[str, str] = {}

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
    # Mask personal data and secrets before every AI call (decision 0003). The salt makes
    # placeholders unguessable; it is required outside local and test.
    privacy_mask: bool = True
    privacy_mask_salt: SecretStr | None = None

    # Scorecard (decision 0002): a rate regresses when it drops by more than this (S5);
    # pass 3 matches two quotes by the same actor that share at least this share of words.
    scorecard_tolerance: float = 0.02
    scorecard_word_overlap: float = 0.6
    # Where the reference sets are kept in the object store (S2): <prefix><set>/...
    scorecard_corpus_prefix: str = "corpus/"
    # Targets shown in the report (S4). Advisory until five sets exist; the gate is S5.
    scorecard_targets: dict[str, float] = {
        "recall": 0.90,
        "precision": 0.85,
        "proof_correct": 0.98,
        "invented_as_stated": 0.0,
        "actor_correct": 0.90,
    }

    # Uploads (decision 0016, P2). The accepted types are keys of `filetypes.ALL_TYPES`, as
    # JSON, e.g. TZ_UPLOAD_ACCEPTED_TYPES=["pdf","docx"]. Word and Excel files are ZIP
    # packages: their unpacked size and part count are limited before they are read.
    upload_accepted_types: tuple[str, ...] = ("pdf", "docx", "xlsx", "csv", "md", "txt")
    upload_max_bytes: int = 50 * 1024 * 1024
    upload_zip_max_unpacked_bytes: int = 500 * 1024 * 1024
    upload_zip_max_parts: int = 10_000
    # Reading (P4, P5). More pages needing OCR than the limit → `requires_review`. A file
    # whose words are kept below `parse_text_kept_min` gets the warning `parser_text_lost`.
    parse_ocr_page_limit: int = 50
    parse_ocr_languages: tuple[str, ...] = ("eng",)
    parse_tracked_changes: Literal["accept", "reject"] = "accept"
    parse_text_kept_min: float = 0.98
    parse_time_limit_seconds: int = 900
    parse_max_documents_per_worker: int = 20
    # Where Docling's models are; the parse image sets it (they are built into the image).
    parse_models_path: str | None = None

    job_heartbeat_timeout_seconds: int = 120
    job_heartbeat_interval_seconds: float = 15.0
    sse_poll_seconds: float = 1.0

    credential_key: SecretStr | None = None
    audit_key: SecretStr | None = None

    # Called through the module: the field `model_validator` (a model name) hides the name.
    @pydantic.model_validator(mode="after")
    def _mask_salt_outside_local(self) -> Self:
        if self.privacy_mask and self.privacy_mask_salt is None and not self._is_local:
            raise ValueError("TZ_PRIVACY_MASK_SALT must be set when TZ_PRIVACY_MASK is on")
        return self

    @pydantic.model_validator(mode="after")
    def _known_upload_types(self) -> Self:
        known = {file_type.key for file_type in ALL_TYPES}
        unknown = [key for key in self.upload_accepted_types if key not in known]
        if unknown:
            raise ValueError(
                f"TZ_UPLOAD_ACCEPTED_TYPES names types with no reader: {', '.join(unknown)}"
            )
        return self

    @pydantic.model_validator(mode="after")
    def _fill_role_labels(self) -> Self:
        unknown = sorted(set(self.role_labels) - set(ROLES))
        if unknown:
            raise ValueError(f"TZ_ROLE_LABELS names unknown roles: {', '.join(unknown)}")
        labels = {role: label.strip() for role, label in self.role_labels.items()}
        if not all(labels.values()):
            raise ValueError("TZ_ROLE_LABELS has an empty label")
        self.role_labels = {**DEFAULT_ROLE_LABELS, **labels}
        return self

    @property
    def _is_local(self) -> bool:
        return self.env in ("local", "test")

    @property
    def mask_salt(self) -> str | None:
        """The salt for `LlmGateway(mask_salt=...)`; None when masking is off."""
        if not self.privacy_mask:
            return None
        if self.privacy_mask_salt is not None:
            return self.privacy_mask_salt.get_secret_value()
        return "local-only-salt"  # local and test only, see the validator

    @property
    def secure_cookies(self) -> bool:
        """Cookies are `Secure` unless the app runs locally or in tests (0004, A5)."""
        return not self._is_local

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
