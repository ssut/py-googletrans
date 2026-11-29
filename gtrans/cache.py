"""TTL response cache with size bound.

Caches successful translations keyed by (text, src, dest, engine-class) so
repeated API calls are free and instant — a big win for the API server use
case. LRU eviction with a background-safe design (single event loop).
"""

from __future__ import annotations

import hashlib
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple


class TTLCache:
    def __init__(self, maxsize: int = 4096, ttl: float = 3600.0):
        self.maxsize = maxsize
        self.ttl = ttl
        self._data: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()

        # stats
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    @staticmethod
    def _key(text: str, src: str, dest: str, ns: str = "") -> str:
        raw = f"{ns}|{src}|{dest}|{text}"
        return hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()

    def get(self, text: str, src: str, dest: str, ns: str = "") -> Optional[Any]:
        key = self._key(text, src, dest, ns)
        item = self._data.get(key)
        if item is None:
            self.misses += 1
            return None
        expires, value = item
        if expires < time.monotonic():
            del self._data[key]
            self.misses += 1
            return None
        self._data.move_to_end(key)
        self.hits += 1
        return value

    def put(self, text: str, src: str, dest: str, value: Any, ns: str = "") -> None:
        key = self._key(text, src, dest, ns)
        self._data[key] = (time.monotonic() + self.ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)
            self.evictions += 1

    def clear(self) -> None:
        self._data.clear()

    def snapshot(self) -> Dict[str, Any]:
        return {
            "size": len(self._data),
            "maxsize": self.maxsize,
            "ttl": self.ttl,
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
        }
