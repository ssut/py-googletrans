"""Translation engine base class and shared request machinery."""

from __future__ import annotations

import asyncio
import random
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

from gtrans.breaker import CircuitBreaker
from gtrans.models import (
    BadRequestError,
    Detected,
    EndpointBlockedError,
    Translated,
)
from gtrans.ratelimit import TokenBucket
from gtrans.utils import safe_json_loads

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Verified live: requests above ~16.3k chars get HTTP 400 from every
# translate_a endpoint, so chunks must stay below this.
SAFE_TEXT_LIMIT = 15000

# Marker Google puts on block pages (rate-limit / suspicious traffic).
_BLOCK_MARKERS = ("<title>Sorry...", "Google Sorry", "/sorry/index", "CaptchaRedirect")

# Hosts that serve the same endpoints; rotating spreads per-host blocks.
GTX_HOSTS = (
    "translate.googleapis.com",
    "translate.google.com",
    "clients5.google.com",
)


class EngineResult:
    """Parsed payload shared between engines and the client layer."""

    __slots__ = ("text", "src", "pronunciation", "extra", "raw")

    def __init__(
        self,
        text: str,
        src: str,
        pronunciation: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
        raw: Any = None,
    ):
        self.text = text
        self.src = src
        self.pronunciation = pronunciation
        self.extra = extra or {}
        self.raw = raw


class BaseEngine(ABC):
    """One translation channel (endpoint family + strategy).

    Engines are stateless parsers around an httpx client; all reliability
    machinery (breaker, rate limit, retry, rotation) lives here so every
    engine gets it for free.
    """

    name = "base"

    def __init__(
        self,
        client: httpx.AsyncClient,
        breaker: Optional[CircuitBreaker] = None,
        rate_limit: Optional[TokenBucket] = None,
        timeout: float = 15.0,
        max_retries: int = 2,
    ):
        self.client = client
        self.breaker = breaker or CircuitBreaker()
        self.rate_limit = rate_limit
        self.timeout = timeout
        self.max_retries = max_retries
        self.total_requests = 0
        self.total_block_pages = 0
        self.last_error: Optional[str] = None

    # ------------------------------------------------------------------
    def _headers(self) -> Dict[str, str]:
        # Minimal browser-like header set. Live-verified: Python's TLS
        # stack is what passes Google's edge filter here (curl gets
        # blocked), so we keep headers light and let TLS do the talking.
        return {
            "User-Agent": DEFAULT_UA,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _classify_failure(self, status_code: int, body: str) -> Optional[Exception]:
        """Map an HTTP response to a typed exception (or None if success)."""
        if status_code == 200:
            return None
        if any(marker in body for marker in _BLOCK_MARKERS) or status_code in (429, 503):
            return EndpointBlockedError(
                f"{self.name}: Google block page / rate limit (HTTP {status_code})"
            )
        if status_code == 400:
            return BadRequestError(f"{self.name}: HTTP 400 for request")
        if status_code in (403,):
            return EndpointBlockedError(f"{self.name}: HTTP 403 forbidden")
        return BadRequestError(f"{self.name}: unexpected HTTP {status_code}")

    async def _fetch_json(
        self, url: str, params: List[Tuple[str, str]]
    ) -> Any:
        """GET with rate limiting, retries, host rotation and block detection.

        Raises typed exceptions; never returns an HTML block page.
        """
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            if self.rate_limit is not None:
                await self.rate_limit.acquire()
            self.total_requests += 1
            try:
                r = await self.client.get(url, params=params, timeout=self.timeout)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = EndpointBlockedError(f"{self.name}: network error ({exc.__class__.__name__})")
                self.last_error = str(last_exc)
                await asyncio.sleep(0.25 * (attempt + 1) + random.random() * 0.2)
                continue

            if r.status_code == 200:
                body = r.text
                if any(marker in body[:512] for marker in _BLOCK_MARKERS):
                    self.total_block_pages += 1
                    last_exc = EndpointBlockedError(f"{self.name}: block page with HTTP 200")
                    self.last_error = str(last_exc)
                    await asyncio.sleep(0.25 * (attempt + 1))
                    continue
                try:
                    return safe_json_loads(body)
                except ValueError as exc:
                    last_exc = BadRequestError(f"{self.name}: unparseable response ({exc})")
                    self.last_error = str(last_exc)
                    continue

            failure = self._classify_failure(r.status_code, r.text)
            if failure is not None:
                if isinstance(failure, EndpointBlockedError):
                    self.total_block_pages += 1
                last_exc = failure
                self.last_error = str(failure)
                await asyncio.sleep(0.25 * (attempt + 1))
                continue
        raise last_exc or EndpointBlockedError(f"{self.name}: exhausted retries")

    # ------------------------------------------------------------------
    @abstractmethod
    async def translate_chunk(
        self, text: str, src: str, dest: str
    ) -> EngineResult:
        """Translate a single chunk (len(text) <= SAFE_TEXT_LIMIT)."""

    @abstractmethod
    async def detect_chunk(self, text: str) -> Tuple[str, float]:
        """Detect the language of a single chunk."""

    # ------------------------------------------------------------------
    def snapshot(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "requests": self.total_requests,
            "block_pages": self.total_block_pages,
            "breaker": self.breaker.snapshot(),
            "last_error": self.last_error,
        }
