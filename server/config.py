"""Server configuration from environment variables.

Everything has a sensible default so `docker run` works with zero config;
the API key defaults to the owner's requested key and can be overridden.
"""

from __future__ import annotations

import os
from typing import List, Tuple


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _get_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _get_keys() -> Tuple[str, ...]:
    raw = os.environ.get("GTRANS_API_KEYS", "")
    if raw.strip():
        return tuple(k.strip() for k in raw.split(",") if k.strip())
    return ("11223344",)  # owner-requested default


class Settings:
    """Immutable-ish settings snapshot evaluated at import time."""

    def __init__(self) -> None:
        self.host: str = os.environ.get("GTRANS_HOST", "0.0.0.0")
        self.port: int = _get_int("GTRANS_PORT", 8000)
        self.workers: int = _get_int("GTRANS_WORKERS", 1)

        self.api_keys: Tuple[str, ...] = _get_keys()
        self.enable_docs: bool = _get_bool("GTRANS_ENABLE_DOCS", True)

        self.upstream_timeout: float = _get_float("GTRANS_UPSTREAM_TIMEOUT", 15.0)
        self.max_retries: int = _get_int("GTRANS_MAX_RETRIES", 2)
        self.proxy: str = os.environ.get("GTRANS_PROXY", "")

        self.cache_ttl: float = _get_float("GTRANS_CACHE_TTL", 3600.0)
        self.cache_maxsize: int = _get_int("GTRANS_CACHE_MAXSIZE", 4096)

        self.rate_limit: float = _get_float("GTRANS_RATE_LIMIT", 20.0)
        self.rate_burst: int = _get_int("GTRANS_RATE_BURST", 40)

    @property
    def auth_enabled(self) -> bool:
        return len(self.api_keys) > 0

    def reload(self) -> "Settings":
        """Re-read the environment (used by tests)."""
        return Settings()


settings = Settings()
