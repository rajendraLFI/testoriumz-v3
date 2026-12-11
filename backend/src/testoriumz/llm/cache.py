"""Answer cache: the same model, system text, prompt and schema give the same answer.

Keys are kept apart per tenant, so one tenant's answers are never served to another.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis


def cache_key(model: str, system: str, prompt: str, schema_name: str) -> str:
    """SHA-256 of model, system, prompt and schema name."""
    payload = json.dumps([model, system, prompt, schema_name], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CachedAnswer:
    model: str
    raw_text: str


class AnswerCache(Protocol):
    async def get(self, tenant_id: str, key: str) -> CachedAnswer | None: ...

    async def set(self, tenant_id: str, key: str, answer: CachedAnswer) -> None: ...


class MemoryAnswerCache:
    def __init__(self) -> None:
        self._answers: dict[tuple[str, str], CachedAnswer] = {}

    async def get(self, tenant_id: str, key: str) -> CachedAnswer | None:
        return self._answers.get((tenant_id, key))

    async def set(self, tenant_id: str, key: str, answer: CachedAnswer) -> None:
        self._answers[(tenant_id, key)] = answer


class RedisAnswerCache:
    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl = ttl_seconds

    @staticmethod
    def _name(tenant_id: str, key: str) -> str:
        return f"llm-answer:{tenant_id}:{key}"

    async def get(self, tenant_id: str, key: str) -> CachedAnswer | None:
        stored = await self._redis.get(self._name(tenant_id, key))
        if stored is None:
            return None
        data = json.loads(stored)
        return CachedAnswer(model=str(data["model"]), raw_text=str(data["raw_text"]))

    async def set(self, tenant_id: str, key: str, answer: CachedAnswer) -> None:
        value = json.dumps({"model": answer.model, "raw_text": answer.raw_text})
        await self._redis.set(self._name(tenant_id, key), value, ex=self._ttl)
