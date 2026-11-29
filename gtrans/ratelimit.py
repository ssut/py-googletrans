"""Token-bucket rate limiter shared by all engines.

Keeps request pressure below Google's soft limits so the egress IP stays
off the ``Sorry...`` blocklist in the first place — prevention rather than
cure. Buckets are process-wide and safe for concurrent asyncio tasks
(single event loop, no lock needed for the pure-Python arithmetic).
"""

from __future__ import annotations

import asyncio
import time
from typing import Dict, Optional


class TokenBucket:
    """Classic token bucket: *rate* tokens per second, burst *capacity*."""

    def __init__(self, rate: float = 20.0, capacity: int = 40):
        self.rate = float(rate)
        self.capacity = float(capacity)
        self._tokens = float(capacity)
        self._updated = time.monotonic()

    def _refill(self) -> None:
        now = time.monotonic()
        self._tokens = min(self.capacity, self._tokens + (now - self._updated) * self.rate)
        self._updated = now

    async def acquire(self, amount: float = 1.0, timeout: Optional[float] = None) -> bool:
        """Wait until *amount* tokens are available.

        Returns True when acquired, False on timeout. When *timeout* is
        None, waits indefinitely.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            self._refill()
            if self._tokens >= amount:
                self._tokens -= amount
                return True
            need = amount - self._tokens
            wait = need / self.rate
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                wait = min(wait, remaining)
            await asyncio.sleep(wait)


class RateLimiterRegistry:
    """Named buckets so the server can expose per-engine limits."""

    def __init__(self) -> None:
        self._buckets: Dict[str, TokenBucket] = {}

    def get_or_create(self, name: str, rate: float, capacity: int) -> TokenBucket:
        bucket = self._buckets.get(name)
        if bucket is None:
            bucket = TokenBucket(rate=rate, capacity=capacity)
            self._buckets[name] = bucket
        return bucket

    def snapshot(self) -> Dict[str, Dict[str, float]]:
        out: Dict[str, Dict[str, float]] = {}
        for name, b in self._buckets.items():
            b._refill()
            out[name] = {
                "rate": b.rate,
                "capacity": b.capacity,
                "tokens": round(b._tokens, 2),
            }
        return out


registry = RateLimiterRegistry()
