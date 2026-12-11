from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest
from google.genai import errors as genai_errors
from pydantic import BaseModel
from structlog.testing import capture_logs

from testoriumz.llm.cache import MemoryAnswerCache, cache_key
from testoriumz.llm.fake import FakeProvider
from testoriumz.llm.provider import (
    Budget,
    LlmBudgetExceeded,
    LlmGateway,
    LlmSchemaError,
    LlmUnavailable,
    Usage,
    build_generate_config,
    cost_of,
    with_retry,
)


class Answer(BaseModel):
    value: int


class Other(BaseModel):
    text: str


def _gateway(fake: FakeProvider, *, budget: Budget | None = None) -> LlmGateway:
    return LlmGateway(fake, cache=MemoryAnswerCache(), budget=budget)


async def _ask(gateway: LlmGateway, prompt: str = "How many?") -> Answer:
    result = await gateway.generate(
        model="m-fast", system="Answer as JSON.", prompt=prompt, schema=Answer, tenant_id="t1"
    )
    return result.parsed


async def test_fake_returns_the_scripted_object_and_records_the_call() -> None:
    fake = FakeProvider({Answer: Answer(value=3)})
    assert await _ask(_gateway(fake)) == Answer(value=3)
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert (call.model, call.schema_name, call.tenant_id, call.temperature) == (
        "m-fast",
        "Answer",
        "t1",
        0.0,
    )


async def test_fake_scripts_a_list_per_schema() -> None:
    fake = FakeProvider({Answer: [Answer(value=1), Answer(value=2)], Other: Other(text="x")})
    gateway = LlmGateway(fake)
    assert [await _ask(gateway, "a"), await _ask(gateway, "b")] == [
        Answer(value=1),
        Answer(value=2),
    ]


async def test_the_same_request_twice_hits_the_cache() -> None:
    fake = FakeProvider({Answer: Answer(value=3)})
    gateway = _gateway(fake)
    first = await gateway.generate(model="m", system="s", prompt="p", schema=Answer, tenant_id="t1")
    second = await gateway.generate(
        model="m", system="s", prompt="p", schema=Answer, tenant_id="t1"
    )
    assert len(fake.calls) == 1
    assert (first.cached, second.cached) == (False, True)
    assert second.parsed == Answer(value=3) and second.usage == Usage(0, 0)


async def test_the_cache_is_kept_apart_per_tenant() -> None:
    fake = FakeProvider({Answer: Answer(value=3)})
    gateway = _gateway(fake)
    for tenant in ("t1", "t2"):
        await gateway.generate(model="m", system="s", prompt="p", schema=Answer, tenant_id=tenant)
    assert len(fake.calls) == 2


async def test_budget_raises_on_the_call_that_passes_it() -> None:
    fake = FakeProvider({Answer: Answer(value=3)}, usage=Usage(10, 5))
    gateway = _gateway(fake, budget=Budget(25))
    await _ask(gateway, "first")  # 15 tokens
    with pytest.raises(LlmBudgetExceeded):
        await _ask(gateway, "second")  # 30 tokens > 25
    await _ask(gateway, "first")  # a cached answer costs nothing


async def test_a_bad_answer_is_a_schema_error() -> None:
    fake = FakeProvider({Answer: '{"value": "not a number"}'})
    with pytest.raises(LlmSchemaError):
        await _ask(LlmGateway(fake))


async def test_an_unscripted_schema_is_unavailable() -> None:
    with pytest.raises(LlmUnavailable):
        await _ask(LlmGateway(FakeProvider({})))


async def test_logs_have_tokens_but_never_prompt_text() -> None:
    fake = FakeProvider({Answer: Answer(value=3)}, usage=Usage(10, 5))
    gateway = LlmGateway(fake, prices={"m-fast": (Decimal("1"), Decimal("2"))})
    with capture_logs() as logs:
        await _ask(gateway, "the secret prompt words")
    calls = [entry for entry in logs if entry["event"] == "llm_call"]
    assert calls and calls[0]["tokens_in"] == 10 and calls[0]["tokens_out"] == 5
    assert calls[0]["cost"] == "0.00002"
    assert "secret prompt words" not in repr(logs)


def test_cost_and_cache_key() -> None:
    prices = {"m": (Decimal("1"), Decimal("2"))}
    assert cost_of("m", Usage(1_000_000, 500_000), prices) == Decimal("2")
    assert cost_of("unknown", Usage(10, 10), prices) == Decimal("0")
    key = cache_key("m", "s", "p", "Answer")
    assert len(key) == 64 and key == cache_key("m", "s", "p", "Answer")
    assert key != cache_key("m", "s", "p", "Other")


def test_gemini_config_is_temperature_zero_json() -> None:
    config = build_generate_config("Be exact.", Answer)
    assert config.temperature == 0.0
    assert config.response_mime_type == "application/json"
    assert config.system_instruction == "Be exact."
    assert config.response_json_schema == Answer.model_json_schema()


def _failing(codes: list[int]) -> tuple[Callable[[], Awaitable[str]], list[int]]:
    seen: list[int] = []

    async def call() -> str:
        if codes:
            code = codes.pop(0)
            seen.append(code)
            raise genai_errors.APIError(code, {"error": {"message": "x"}})
        return "ok"

    return call, seen


async def _no_sleep(seconds: float) -> None:
    return None


async def test_retry_on_429_and_5xx_then_succeed() -> None:
    call, seen = _failing([429, 503])
    assert await with_retry(call, attempts=3, base_delay=1, sleep=_no_sleep) == "ok"
    assert seen == [429, 503]


async def test_no_retry_on_a_client_error() -> None:
    call, seen = _failing([400, 400])
    with pytest.raises(LlmUnavailable):
        await with_retry(call, attempts=3, base_delay=1, sleep=_no_sleep)
    assert seen == [400]


async def test_retries_run_out() -> None:
    call, seen = _failing([500, 500, 500])
    with pytest.raises(LlmUnavailable):
        await with_retry(call, attempts=3, base_delay=1, sleep=_no_sleep)
    assert seen == [500, 500, 500]


async def test_fake_embeddings_are_stable() -> None:
    fake = FakeProvider({}, embedding_size=4)
    first = await fake.embed(["a", "b"], tenant_id="t1")
    assert len(first) == 2 and len(first[0]) == 4
    assert first == await fake.embed(["a", "b"], tenant_id="t1")
