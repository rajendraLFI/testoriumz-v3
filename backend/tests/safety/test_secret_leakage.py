"""Safety: no seeded secret or personal value leaves through an AI call (decision 0003).

With masking on, the provider's recorded inputs, the answer cache and every log line hold
none of the seeded values, for both generation and embeddings, while the caller still
gets the original values back.
"""

import pytest
from pydantic import BaseModel
from structlog.testing import capture_logs

from testoriumz.llm.cache import MemoryAnswerCache
from testoriumz.llm.fake import FakeCall, FakeProvider
from testoriumz.llm.provider import LlmGateway

pytestmark = pytest.mark.safety

SEEDED = (
    "priya.raman@example.com",
    "+44 20 7946 0958",
    "4111 1111 1111 1111",
    "GB82 WEST 1234 5698 7654 32",
    "sk_live_51HxYzAbCdEf",
    "Hunter2-very-secret",
)
DOCUMENT = (
    "BR-7: the system emails the receipt to priya.raman@example.com.\n"
    "Support line: +44 20 7946 0958. Test card 4111 1111 1111 1111.\n"
    "Refunds go to GB82 WEST 1234 5698 7654 32.\n"
    "Config: api_key = sk_live_51HxYzAbCdEf and password: Hunter2-very-secret\n"
    "Limit 50,000 per day from 2026-12-11."
)


class Extracted(BaseModel):
    quote: str


def _echo(call: FakeCall) -> Extracted:
    return Extracted(quote=call.prompt)


async def test_no_seeded_value_reaches_the_provider_the_cache_or_the_logs() -> None:
    fake = FakeProvider({Extracted: _echo})
    cache = MemoryAnswerCache()
    gateway = LlmGateway(fake, cache=cache, mask_salt="safety-salt")
    with capture_logs() as logs:
        result = await gateway.generate(
            model="m", system="Extract.", prompt=DOCUMENT, schema=Extracted, tenant_id="t1"
        )
        again = await gateway.generate(
            model="m", system="Extract.", prompt=DOCUMENT, schema=Extracted, tenant_id="t1"
        )
        await gateway.embed([DOCUMENT], tenant_id="t1")

    left_the_app = repr(fake.calls) + repr(fake.embed_calls)
    kept = repr(cache._answers)
    logged = repr(logs)
    for value in SEEDED:
        assert value not in left_the_app, value
        assert value not in kept, value
        assert value not in logged, value
    assert "50,000" in left_the_app and "2026-12-11" in left_the_app  # business values stay
    assert result.parsed.quote == DOCUMENT and again.parsed.quote == DOCUMENT
    assert len(fake.calls) == 1  # the second answer came from the (masked) cache
