"""Masking inside the LLM gateway (decision 0003, M3 to M5)."""

import pytest
from pydantic import BaseModel, SecretStr, ValidationError
from structlog.testing import capture_logs

from testoriumz.config import Settings
from testoriumz.llm.cache import MemoryAnswerCache
from testoriumz.llm.fake import FakeCall, FakeProvider
from testoriumz.llm.provider import LlmGateway

EMAIL = "jane.smith@example.org"
SECRET = "sk_live_ABCDEF123456"
PROMPT = f"Requirement: send the receipt to {EMAIL}. Config api_key: {SECRET}"


class Quote(BaseModel):
    quote: str
    parts: list[str]
    by_kind: dict[str, str]


def _echo(call: FakeCall) -> Quote:
    """The model quotes the prompt back, as an extraction step does."""
    return Quote(quote=call.prompt, parts=[call.prompt], by_kind={"text": call.prompt})


def _gateway(
    fake: FakeProvider, cache: MemoryAnswerCache | None = None, salt: str | None = "s1"
) -> LlmGateway:
    return LlmGateway(fake, cache=cache, mask_salt=salt)


async def _ask(gateway: LlmGateway, *, mask: bool = True) -> Quote:
    result = await gateway.generate(
        model="m",
        system=f"Contact {EMAIL} with questions.",
        prompt=PROMPT,
        schema=Quote,
        tenant_id="t1",
        mask=mask,
    )
    return result.parsed


async def test_the_provider_sees_only_masked_text() -> None:
    fake = FakeProvider({Quote: _echo})
    await _ask(_gateway(fake))
    sent = fake.calls[0].system + fake.calls[0].prompt
    assert EMAIL not in sent and SECRET not in sent
    assert "«EMAIL_" in sent and "api_key: «SECRET_" in sent


async def test_the_answer_comes_back_with_the_original_values_everywhere() -> None:
    fake = FakeProvider({Quote: _echo})
    gateway = _gateway(fake)
    result = await gateway.generate(
        model="m", system="s", prompt=PROMPT, schema=Quote, tenant_id="t1"
    )
    assert result.parsed == Quote(quote=PROMPT, parts=[PROMPT], by_kind={"text": PROMPT})
    assert EMAIL in result.raw_text and "«" not in result.raw_text


async def test_the_cache_holds_masked_text_only_and_still_answers() -> None:
    fake = FakeProvider({Quote: _echo})
    cache = MemoryAnswerCache()
    gateway = _gateway(fake, cache)
    first = await _ask(gateway)
    second = await _ask(gateway)
    assert len(fake.calls) == 1  # the second answer came from the cache
    assert first == second and first.quote == PROMPT
    stored = repr(cache._answers)
    assert EMAIL not in stored and SECRET not in stored


async def test_embeddings_are_masked() -> None:
    fake = FakeProvider({})
    vectors = await _gateway(fake).embed([PROMPT, "plain"], tenant_id="t1")
    assert len(vectors) == 2
    assert EMAIL not in repr(fake.embed_calls) and SECRET not in repr(fake.embed_calls)
    assert fake.embed_calls[0][1] == "plain"


async def test_the_same_text_embeds_the_same_way_every_time() -> None:
    fake = FakeProvider({})
    gateway = _gateway(fake)
    one = await gateway.embed([PROMPT], tenant_id="t1")
    two = await gateway.embed([PROMPT], tenant_id="t1")
    assert one == two


async def test_counts_are_logged_never_values() -> None:
    fake = FakeProvider({Quote: _echo})
    with capture_logs() as logs:
        await _ask(_gateway(fake))
    masked = [entry for entry in logs if entry["event"] == "llm_masked"]
    assert masked and masked[0]["counts"] == {"SECRET": 1, "EMAIL": 2}
    assert EMAIL not in repr(logs) and SECRET not in repr(logs) and "«" not in repr(logs)


async def test_a_project_with_masking_off_sends_the_text_as_it_is() -> None:
    fake = FakeProvider({Quote: _echo})
    await _ask(_gateway(fake), mask=False)
    assert EMAIL in fake.calls[0].prompt


async def test_an_installation_with_masking_off_sends_the_text_as_it_is() -> None:
    fake = FakeProvider({Quote: _echo})
    await _ask(_gateway(fake, salt=None))
    assert EMAIL in fake.calls[0].prompt


async def test_a_placeholder_the_model_changed_stays_as_it_is() -> None:
    def broken(call: FakeCall) -> Quote:
        return Quote(quote="«EMAIL_zzzz»", parts=[], by_kind={})

    result = await _ask(_gateway(FakeProvider({Quote: broken})))
    assert result.quote == "«EMAIL_zzzz»"


# ---- settings (0003, M2 and M5) ----------------------------------------------------------


def _settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_masking_is_on_by_default_with_a_local_salt() -> None:
    settings = _settings(env="local")
    assert settings.privacy_mask is True
    assert settings.mask_salt


def test_the_salt_setting_is_used_when_given() -> None:
    assert _settings(privacy_mask_salt=SecretStr("abc")).mask_salt == "abc"


def test_masking_off_gives_no_salt() -> None:
    assert _settings(privacy_mask=False).mask_salt is None


@pytest.mark.parametrize("env", ["staging", "production"])
def test_outside_local_masking_needs_its_salt(env: str) -> None:
    with pytest.raises(ValidationError, match="TZ_PRIVACY_MASK_SALT"):
        _settings(env=env)
    assert _settings(env=env, privacy_mask_salt=SecretStr("s")).mask_salt == "s"
    assert _settings(env=env, privacy_mask=False).mask_salt is None
