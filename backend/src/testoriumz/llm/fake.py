"""A scripted provider for tests: answers by schema, and records every call."""

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from testoriumz.llm.provider import TEMPERATURE, LlmResult, LlmUnavailable, Usage, parse_answer


@dataclass(frozen=True)
class FakeCall:
    model: str
    system: str
    prompt: str
    schema_name: str
    tenant_id: str
    temperature: float = TEMPERATURE


Answer = BaseModel | str
# Per schema: one answer for every call, a list used in turn, or a function of the call.
# A str is the raw answer text, so tests can script answers that do not parse.
Script = Answer | Sequence[Answer] | Callable[[FakeCall], Answer]

DEFAULT_USAGE = Usage(10, 5)


class FakeProvider:
    def __init__(
        self,
        scripted: Mapping[type[BaseModel], Script],
        *,
        usage: Usage = DEFAULT_USAGE,
        embedding_size: int = 8,
    ) -> None:
        self._scripted = dict(scripted)
        self._turns: dict[type[BaseModel], int] = {}
        self._usage = usage
        self._embedding_size = embedding_size
        self.calls: list[FakeCall] = []
        self.embed_calls: list[list[str]] = []

    def _answer(self, schema: type[BaseModel], call: FakeCall) -> Answer:
        if schema not in self._scripted:
            raise LlmUnavailable(f"No scripted answer for {schema.__name__}")
        script = self._scripted[schema]
        if isinstance(script, BaseModel | str):
            return script
        if callable(script):
            return script(call)
        turn = self._turns.get(schema, 0)
        self._turns[schema] = turn + 1
        return script[min(turn, len(script) - 1)]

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
        call = FakeCall(model, system, prompt, schema.__name__, tenant_id)
        self.calls.append(call)
        answer = self._answer(schema, call)
        raw_text = answer if isinstance(answer, str) else answer.model_dump_json()
        return LlmResult(parse_answer(schema, raw_text), model, self._usage, raw_text)

    async def embed(self, texts: Sequence[str], *, tenant_id: str) -> list[list[float]]:
        self.embed_calls.append(list(texts))
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [digest[i % len(digest)] / 255 for i in range(self._embedding_size)]
