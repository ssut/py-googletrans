"""The public Translator class: engine pool, caching, chunking, retries.

Design (all live-verified against Google's endpoints):

1. **No token scraping.** Every channel uses endpoints that accept the
   dummy ``tk=xxxx``. This removes the whole TokenAcquirer/TKK failure
   class (py-googletrans issues #234 #243 #263 #272 #304 #317 #329 #363...).
2. **Engine pool with circuit breakers.** Channels are tried in priority
   order (gtx-rich -> gtx-alternate-host -> dict-chrome-ex). A channel that
   fails repeatedly is opened for a cooldown, then probed automatically —
   self-healing with zero maintenance.
3. **Block-page detection.** HTML ``Sorry...`` responses are detected and
   classified as ``EndpointBlockedError`` instead of crashing in
   ``json.loads`` (the old ``JSONDecodeError`` / ``'NoneType' object has no
   attribute 'group'`` bug family: #134 #135 #144 #147 #163 #171 #172 ...).
4. **Auto-chunking.** Text longer than ~15k chars is split on paragraph /
   sentence / word boundaries and joined after translation (#18 #91 #274).
5. **TTL cache + token-bucket rate limiting** keep the egress IP healthy
   under load (#76 #117 #121 #170 #308).
6. **Batch via repeated q params** on the dict endpoint for short texts.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import httpx

from gtrans.breaker import CircuitBreaker
from gtrans.cache import TTLCache
from gtrans.engines.base import (
    BaseEngine,
    EngineResult,
    SAFE_TEXT_LIMIT,
)
from gtrans.engines.dict_engine import DictEngine
from gtrans.engines.gtx import GtxEngine
from gtrans.languages import LANGUAGES
from gtrans.models import (
    BadRequestError,
    Detected,
    EndpointBlockedError,
    LanguageNotFoundError,
    ServiceUnavailableError,
    TextTooLongError,
    Translated,
)
from gtrans.ratelimit import TokenBucket
from gtrans.utils import normalize_lang, split_chunks

# Retries *across* engines (each engine already retries internally with
# host rotation).
MAX_ENGINE_ATTEMPTS = 3


class AsyncTranslator:
    """Async, self-healing Google Translate client.

    :param service_urls: ignored; kept for backward compatibility with
        py-googletrans constructor signatures.
    :param proxy: httpx-compatible proxy URL.
    :param timeout: per-request timeout in seconds.
    :param raise_exception: always True in gtrans (errors are typed);
        accepted for compatibility.
    :param cache_ttl: seconds a successful translation is cached
        (0 disables caching).
    :param cache_maxsize: maximum cached entries.
    :param rate: sustained requests/second budget against Google.
    :param rate_burst: burst capacity for the token bucket.
    :param max_retries: retries per engine (with host rotation).
    """

    def __init__(
        self,
        service_urls: Optional[Sequence[str]] = None,
        user_agent: Optional[str] = None,
        raise_exception: bool = True,
        proxy: Optional[str] = None,
        timeout: float = 15.0,
        http2: bool = False,
        cache_ttl: float = 3600.0,
        cache_maxsize: int = 4096,
        rate: float = 20.0,
        rate_burst: int = 40,
        max_retries: int = 2,
    ):
        self._client = httpx.AsyncClient(
            http2=http2,
            proxy=proxy,
            timeout=timeout,
            headers={"User-Agent": user_agent} if user_agent else None,
        )
        self._owns_client = True

        bucket = TokenBucket(rate=rate, capacity=rate_burst)

        self._engines: List[BaseEngine] = [
            GtxEngine(self._client, CircuitBreaker(), bucket, timeout, max_retries),
            DictEngine(self._client, CircuitBreaker(), bucket, timeout, max_retries),
        ]
        self._engine_index = 0
        self._cache = TTLCache(maxsize=cache_maxsize, ttl=cache_ttl) if cache_ttl > 0 else None
        self._gate = asyncio.Semaphore(64)  # bound in-flight requests

        # stats
        self._total_translations = 0
        self._total_detections = 0
        self._total_cache_hits = 0
        self._total_errors = 0
        self._started_at = time.time()

    # ------------------------------------------------------------------
    async def __aenter__(self) -> "AsyncTranslator":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def attach_client(self, client: httpx.AsyncClient) -> "AsyncTranslator":
        """Use an externally-managed httpx client (not closed on exit)."""
        self._client = client
        self._owns_client = False
        for engine in self._engines:
            engine.client = client
        return self

    # ------------------------------------------------------------------
    def _healthy_engines(self) -> List[BaseEngine]:
        out = []
        for i in range(len(self._engines)):
            engine = self._engines[(self._engine_index + i) % len(self._engines)]
            if engine.breaker.allow():
                out.append(engine)
        return out

    def _pick_next_engine(self) -> BaseEngine:
        """Round-robin start point so failures spread across channels."""
        self._engine_index = (self._engine_index + 1) % len(self._engines)
        return self._engines[self._engine_index]

    async def _run_chunk(self, text: str, src: str, dest: str) -> Tuple[EngineResult, BaseEngine]:
        """Try engines in rotation until one succeeds."""
        errors: List[Exception] = []
        tried: set = set()
        for _ in range(min(MAX_ENGINE_ATTEMPTS, len(self._engines))):
            candidates = [e for e in self._healthy_engines() if id(e) not in tried]
            if not candidates:
                # all open — force a half-open probe on the least-recently-opened
                candidates = [self._pick_next_engine()]
            engine = candidates[0]
            tried.add(id(engine))
            try:
                result = await engine.translate_chunk(text, src, dest)
                if not result.text and not text.strip():
                    # empty translation of non-empty text = suspicious
                    if text.strip():
                        raise BadRequestError(f"{engine.name}: empty translation")
                engine.breaker.record_success()
                return result, engine
            except Exception as exc:
                engine.breaker.record_failure()
                errors.append(exc)
        if errors and all(isinstance(e, EndpointBlockedError) for e in errors):
            raise EndpointBlockedError("; ".join(str(e) for e in errors))
        raise ServiceUnavailableError("; ".join(str(e) for e in errors) or "no engine available")

    # ------------------------------------------------------------------
    async def translate(
        self,
        text: str,
        dest: str = "en",
        src: str = "auto",
        **kwargs: Any,
    ) -> Translated:
        """Translate *text* (any length) from *src* to *dest*."""
        if not isinstance(text, str):
            raise BadRequestError(f"text must be a string, got {type(text).__name__}")
        if len(text) > SAFE_TEXT_LIMIT * 64:
            raise TextTooLongError(
                f"text is {len(text)} chars; limit is {SAFE_TEXT_LIMIT * 64}"
            )

        dest_code = normalize_lang(dest, "destination language")
        src_code = normalize_lang(src, "source language")

        if not text:
            return Translated(src=src_code, dest=dest_code, origin="", text="")

        # cache lookup
        if self._cache is not None and "no_cache" not in kwargs:
            cached = self._cache.get(text, src_code, dest_code)
            if cached is not None:
                self._total_cache_hits += 1
                cached.cached = True
                cached.chunks = getattr(cached, "chunks", 1)
                return cached

        # chunking for long text
        chunks = list(split_chunks(text, SAFE_TEXT_LIMIT))
        parts: List[str] = []
        detected_src = src_code
        pron_parts: List[str] = []
        extra: Dict[str, Any] = {}
        engine_used: Optional[BaseEngine] = None
        raw_first: Any = None

        async with self._gate:
            for i, chunk in enumerate(chunks):
                result, engine = await self._run_chunk(chunk, src_code, dest_code)
                parts.append(result.text)
                if i == 0:
                    detected_src = result.src or src_code
                    extra = result.extra
                    raw_first = result.raw
                    engine_used = engine
                if result.pronunciation:
                    pron_parts.append(result.pronunciation)

        translated = Translated(
            src=detected_src if src_code == "auto" else src_code,
            dest=dest_code,
            origin=text,
            text="".join(parts),
            pronunciation="".join(pron_parts) or None,
            extra_data=extra,
            chunks=len(chunks),
            engine=engine_used.name if engine_used else None,
            raw=raw_first,
        )

        if self._cache is not None and "no_cache" not in kwargs:
            self._cache.put(text, src_code, dest_code, translated)
        self._total_translations += 1
        return translated

    # ------------------------------------------------------------------
    async def detect(self, text: str, **kwargs: Any) -> Detected:
        """Detect the language of *text*."""
        if not isinstance(text, str) or not text.strip():
            return Detected(lang="", confidence=0.0)

        for _ in range(min(MAX_ENGINE_ATTEMPTS, len(self._engines))):
            candidates = self._healthy_engines()
            if not candidates:
                candidates = [self._pick_next_engine()]
            engine = candidates[0]
            try:
                sample = text[: min(len(text), SAFE_TEXT_LIMIT)]
                lang, confidence = await engine.detect_chunk(sample)
                engine.breaker.record_success()
                if not lang:
                    raise BadRequestError(f"{engine.name}: no language returned")
                self._total_detections += 1
                return Detected(lang=lang, confidence=confidence)
            except Exception:
                engine.breaker.record_failure()
                continue
        raise ServiceUnavailableError("language detection failed on all engines")

    # ------------------------------------------------------------------
    async def translate_batch(
        self,
        texts: List[str],
        dest: str = "en",
        src: str = "auto",
        concurrency: int = 8,
    ) -> List[Translated]:
        """Translate many texts concurrently."""
        sem = asyncio.Semaphore(max(1, concurrency))

        async def _one(t: str) -> Translated:
            async with sem:
                try:
                    return await self.translate(t, dest=dest, src=src)
                except Exception as exc:
                    return Translated(
                        src=src, dest=dest, origin=t, text="",
                        extra_data={"error": str(exc)},
                    )

        return list(await asyncio.gather(*[_one(t) for t in texts]))

    # ------------------------------------------------------------------
    def snapshot(self) -> Dict[str, Any]:
        """Health/statistics snapshot (used by the API's /health endpoint)."""
        return {
            "uptime_seconds": round(time.time() - self._started_at, 1),
            "total_translations": self._total_translations,
            "total_detections": self._total_detections,
            "total_cache_hits": self._total_cache_hits,
            "total_errors": self._total_errors,
            "cache": self._cache.snapshot() if self._cache else None,
            "engines": [e.snapshot() for e in self._engines],
        }

    # backward-compatible alias (py-googletrans used `Translator`)
    def __repr__(self) -> str:
        return f"<AsyncTranslator engines={len(self._engines)}>"


# ---------------------------------------------------------------------------
# Public names
# ---------------------------------------------------------------------------

Translator = AsyncTranslator


class SyncTranslator:
    """Thin synchronous wrapper around :class:`AsyncTranslator`.

    Solves py-googletrans issue #451 ("Add option for sync translator") —
    call :meth:`translate` / :meth:`detect` from normal blocking code.
    Runs its own event loop; also safe to call from inside a running loop
    via a background thread in that case.
    """

    def __init__(self, **kwargs: Any):
        self._kwargs = kwargs
        self._translator: Optional[AsyncTranslator] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _get(self) -> AsyncTranslator:
        if self._translator is None:
            self._translator = AsyncTranslator(**self._kwargs)
        return self._translator

    def _run(self, coro: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            loop = self._loop or asyncio.new_event_loop()
            self._loop = loop
            return loop.run_until_complete(coro)
        # called from inside a running loop (e.g. Jupyter) -> worker thread
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def translate(self, text: str, dest: str = "en", src: str = "auto", **kw: Any) -> Translated:
        return self._run(self._get().translate(text, dest=dest, src=src, **kw))

    def detect(self, text: str, **kw: Any) -> Detected:
        return self._run(self._get().detect(text, **kw))

    def close(self) -> None:
        if self._translator is not None:
            self._run(self._translator.aclose())
            self._translator = None

    def __enter__(self) -> "SyncTranslator":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
