"""The one way to call a language model.

- `LlmProvider` is the protocol; `GeminiProvider` is the real one, `FakeProvider` (fake.py)
  the test one.
- `LlmGateway` wraps any provider with masking, the answer cache, the run budget and the
  call log.
- Masking (decision 0003) happens first: the provider and the cache only ever see masked
  text, and the answer is unmasked before it is returned, so code checks see the original.
- Temperature is always 0. Logs hold tokens and cost, never prompt text.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx
import structlog
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from testoriumz.errors import AppError
from testoriumz.llm.cache import AnswerCache, CachedAnswer, cache_key
from testoriumz.llm.redact import Masker

log = structlog.get_logger(__name__)

TEMPERATURE = 0.0
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
MILLION = Decimal(1_000_000)

Prices = Mapping[str, tuple[Decimal, Decimal]]


class LlmError(AppError):
    status = 502
    code = "llm_error"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(type(self).code, message, details)


class LlmUnavailable(LlmError):
    status = 503
    code = "llm_unavailable"


class LlmSchemaError(LlmError):
    code = "llm_schema_error"


class LlmBudgetExceeded(LlmError):
    status = 409
    code = "llm_budget_exceeded"


@dataclass(frozen=True)
class Usage:
    tokens_in: int
    tokens_out: int

    @property
    def total(self) -> int:
        return self.tokens_in + self.tokens_out


@dataclass(frozen=True)
class LlmResult[T: BaseModel]:
    parsed: T
    model: str
    usage: Usage
    raw_text: str
    cached: bool = False


class LlmProvider(Protocol):
    async def generate[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: type[T],
        tenant_id: str,
        timeout_seconds: float | None = None,
    ) -> LlmResult[T]: ...

    async def embed(self, texts: Sequence[str], *, tenant_id: str) -> list[list[float]]: ...


def parse_answer[T: BaseModel](schema: type[T], raw_text: str) -> T:
    try:
        return schema.model_validate_json(raw_text)
    except ValidationError as exc:
        raise LlmSchemaError(
            f"The answer does not match {schema.__name__}", {"errors": exc.error_count()}
        ) from exc


class Budget:
    """Tokens one job run may spend. The call that passes the limit raises."""

    def __init__(self, limit_tokens: int) -> None:
        self.limit_tokens = limit_tokens
        self.used_tokens = 0

    def charge(self, usage: Usage) -> None:
        self.used_tokens += usage.total
        if self.used_tokens > self.limit_tokens:
            raise LlmBudgetExceeded(
                "This run has used its token budget",
                {"limit": self.limit_tokens, "used": self.used_tokens},
            )


def cost_of(model: str, usage: Usage, prices: Prices) -> Decimal:
    price_in, price_out = prices.get(model, (Decimal(0), Decimal(0)))
    return (usage.tokens_in * price_in + usage.tokens_out * price_out) / MILLION


def _unmask_value(value: Any, masker: Masker) -> Any:
    if isinstance(value, str):
        return masker.unmask(value)
    if isinstance(value, list):
        return [_unmask_value(v, masker) for v in value]
    if isinstance(value, dict):
        return {k: _unmask_value(v, masker) for k, v in value.items()}
    return value


def _unmask_parsed[T: BaseModel](parsed: T, masker: Masker) -> T:
    return type(parsed).model_validate(_unmask_value(parsed.model_dump(mode="python"), masker))


class LlmGateway:
    """Masking, cache, budget and logging around a provider. Modules call this, never a
    provider.

    `mask_salt` None turns masking off for the installation (`TZ_PRIVACY_MASK=false`);
    `mask=False` on a call turns it off for one project's call (0003, M5).
    """

    def __init__(
        self,
        provider: LlmProvider,
        *,
        cache: AnswerCache | None = None,
        budget: Budget | None = None,
        prices: Prices | None = None,
        mask_salt: str | None = None,
    ) -> None:
        self.provider = provider
        self.cache = cache
        self.budget = budget
        self.prices: Prices = prices or {}
        self.mask_salt = mask_salt

    def _masker(self, mask: bool) -> Masker | None:
        return Masker(self.mask_salt) if mask and self.mask_salt else None

    @staticmethod
    def _log_masked(masker: Masker | None, tenant_id: str, what: str) -> None:
        counts = masker.counts() if masker is not None else {}
        if counts:
            log.info("llm_masked", what=what, counts=counts, tenant_id=tenant_id)

    async def generate[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: type[T],
        tenant_id: str,
        timeout_seconds: float | None = None,
        mask: bool = True,
    ) -> LlmResult[T]:
        masker = self._masker(mask)
        if masker is not None:
            system, prompt = masker.mask(system), masker.mask(prompt)
            self._log_masked(masker, tenant_id, "generate")
        result = await self._generate(model, system, prompt, schema, tenant_id, timeout_seconds)
        if masker is None:
            return result
        return LlmResult(
            _unmask_parsed(result.parsed, masker),
            result.model,
            result.usage,
            masker.unmask(result.raw_text),
            cached=result.cached,
        )

    async def _generate[T: BaseModel](
        self,
        model: str,
        system: str,
        prompt: str,
        schema: type[T],
        tenant_id: str,
        timeout_seconds: float | None,
    ) -> LlmResult[T]:
        """Cache, provider, budget and log, on text that is already masked."""
        key = cache_key(model, system, prompt, schema.__name__)
        if self.cache is not None:
            hit = await self.cache.get(tenant_id, key)
            if hit is not None:
                try:
                    parsed = schema.model_validate_json(hit.raw_text)
                except ValidationError:
                    pass  # the schema changed since it was cached: ask again
                else:
                    log.info("llm_call", model=model, schema=schema.__name__, cached=True,
                             tenant_id=tenant_id, tokens_in=0, tokens_out=0, cost="0")  # fmt: skip
                    return LlmResult(parsed, hit.model, Usage(0, 0), hit.raw_text, cached=True)

        started = time.perf_counter()
        result = await self.provider.generate(
            model=model,
            system=system,
            prompt=prompt,
            schema=schema,
            tenant_id=tenant_id,
            timeout_seconds=timeout_seconds,
        )
        log.info(
            "llm_call",
            model=result.model,
            schema=schema.__name__,
            cached=False,
            tenant_id=tenant_id,
            tokens_in=result.usage.tokens_in,
            tokens_out=result.usage.tokens_out,
            cost=str(cost_of(result.model, result.usage, self.prices)),
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
        if self.cache is not None:
            await self.cache.set(tenant_id, key, CachedAnswer(result.model, result.raw_text))
        if self.budget is not None:
            self.budget.charge(result.usage)
        return result

    async def embed(
        self, texts: Sequence[str], *, tenant_id: str, mask: bool = True
    ) -> list[list[float]]:
        masker = self._masker(mask)
        if masker is not None:
            texts = [masker.mask(text) for text in texts]
            self._log_masked(masker, tenant_id, "embed")
        vectors = await self.provider.embed(texts, tenant_id=tenant_id)
        log.info("llm_embed", tenant_id=tenant_id, count=len(texts))
        return vectors


# ---- Gemini ----------------------------------------------------------------------------


def build_generate_config(
    system: str, schema: type[BaseModel]
) -> genai_types.GenerateContentConfig:
    return genai_types.GenerateContentConfig(
        system_instruction=system,
        temperature=TEMPERATURE,
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
    )


async def with_retry[R](
    call: Callable[[], Awaitable[R]],
    *,
    attempts: int,
    base_delay: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> R:
    """Retries 429, 5xx, timeouts and network errors with exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return await call()
        except genai_errors.APIError as exc:
            if exc.code not in RETRYABLE_STATUS:
                raise LlmUnavailable("The model refused the request", {"status": exc.code}) from exc
            if attempt == attempts:
                raise LlmUnavailable(
                    "The model is unavailable", {"status": exc.code, "attempts": attempts}
                ) from exc
        except (TimeoutError, httpx.TransportError) as exc:
            if attempt == attempts:
                raise LlmUnavailable(
                    "The model did not answer in time", {"attempts": attempts}
                ) from exc
        await sleep(base_delay * 2 ** (attempt - 1))
    raise LlmUnavailable("No attempts were made", {"attempts": attempts})


class RateLimiter:
    """At most `per_minute` calls a minute from this process, spread evenly."""

    def __init__(self, per_minute: int) -> None:
        self._interval = 60.0 / per_minute if per_minute > 0 else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._next - now
            self._next = max(now, self._next) + self._interval
        if wait > 0:
            await asyncio.sleep(wait)


class GeminiProvider:
    def __init__(
        self,
        *,
        api_key: str,
        embedding_model: str,
        timeout_seconds: float,
        attempts: int,
        per_minute: int,
        base_delay: float = 1.0,
        client: genai.Client | None = None,
    ) -> None:
        self._client = client or genai.Client(api_key=api_key)
        self._embedding_model = embedding_model
        self._timeout = timeout_seconds
        self._attempts = attempts
        self._base_delay = base_delay
        self._limiter = RateLimiter(per_minute)

    async def generate[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: type[T],
        tenant_id: str,
        timeout_seconds: float | None = None,
    ) -> LlmResult[T]:
        config = build_generate_config(system, schema)
        timeout = timeout_seconds or self._timeout

        async def call() -> genai_types.GenerateContentResponse:
            await self._limiter.acquire()
            return await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=model, contents=prompt, config=config
                ),
                timeout,
            )

        response = await with_retry(call, attempts=self._attempts, base_delay=self._base_delay)
        raw_text = response.text or ""
        meta = response.usage_metadata
        usage = Usage(
            tokens_in=(meta.prompt_token_count or 0) if meta else 0,
            tokens_out=(meta.candidates_token_count or 0) if meta else 0,
        )
        return LlmResult(parse_answer(schema, raw_text), model, usage, raw_text)

    async def embed(self, texts: Sequence[str], *, tenant_id: str) -> list[list[float]]:
        async def call() -> genai_types.EmbedContentResponse:
            await self._limiter.acquire()
            return await asyncio.wait_for(
                self._client.aio.models.embed_content(
                    model=self._embedding_model, contents=list(texts)
                ),
                self._timeout,
            )

        response = await with_retry(call, attempts=self._attempts, base_delay=self._base_delay)
        return [list(item.values or []) for item in response.embeddings or []]
