"""Redis helpers: idempotency reservations and prefix-scoped cleanup."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from redis import Redis


class Idempotency:
    """First-writer-wins reservation keyed by the caller supplied Idempotency-Key.

    A repeat within the TTL returns the stored response verbatim, so a retried
    send never creates a second outbox row.
    """

    def __init__(self, client: Redis, prefix: str, ttl_seconds: int = 86400) -> None:
        self._client = client
        self._prefix = prefix
        self._ttl = ttl_seconds

    def _key(self, name: str) -> str:
        return self._prefix + ":idem:" + name

    def begin(self, name: str) -> tuple[str, dict[str, Any] | None]:
        key = self._key(name)
        token = uuid.uuid4().hex
        if self._client.set(key, "pending:" + token, nx=True, ex=self._ttl):
            return "reserved", None
        deadline = time.time() + 2.0
        while time.time() < deadline:
            value = self._client.get(key)
            if isinstance(value, bytes):
                value = value.decode("utf-8")
            if value and not value.startswith("pending:"):
                return "hit", json.loads(value)
            time.sleep(0.02)
        return "busy", None

    def finish(self, name: str, payload: dict[str, Any]) -> None:
        self._client.set(
            self._key(name), json.dumps(payload, ensure_ascii=False), ex=self._ttl
        )

    def release(self, name: str) -> None:
        self._client.delete(self._key(name))


def clear_prefix(client: Redis, prefix: str) -> int:
    """Delete every key this service owns, leaving other Redis users untouched."""
    removed = 0
    pattern = prefix + ":*"
    batch: list[str] = []
    for key in client.scan_iter(match=pattern, count=500):
        batch.append(key if isinstance(key, str) else key.decode("utf-8"))
        if len(batch) >= 500:
            removed += client.delete(*batch)
            batch = []
    if batch:
        removed += client.delete(*batch)
    return int(removed)
