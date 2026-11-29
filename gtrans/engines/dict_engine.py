"""Fallback engine: ``translate_a/t`` with ``client=dict-chrome-ex``.

This endpoint is what the Chrome browser's built-in dictionary uses. It
returns plain ``[[text, src]]`` pairs, supports native batching via
repeated ``q`` parameters, and — crucially — keeps serving from IPs where
the webapp endpoints return the ``Sorry...`` block page. That makes it the
perfect last-resort channel when gtx is blocked.
"""

from __future__ import annotations

from typing import Any, List, Tuple

import httpx

from gtrans.engines.base import (
    BaseEngine,
    EngineResult,
    GTX_HOSTS,
    SAFE_TEXT_LIMIT,
)
from gtrans.models import BadRequestError

DICT_HOSTS = (
    "clients5.google.com",
    "translate.googleapis.com",
    "translate.google.com",
)


class DictEngine(BaseEngine):
    name = "dict-chrome-ex"

    def _t_url(self, host: str) -> str:
        return f"https://{host}/translate_a/t"

    async def _request_one(self, text: str, src: str, dest: str) -> Any:
        last_exc = None
        hosts = list(DICT_HOSTS)
        for attempt in range(self.max_retries + 1):
            host = hosts[attempt % len(hosts)]
            params = [
                ("client", "dict-chrome-ex"),
                ("sl", src),
                ("tl", dest),
                ("q", text),
            ]
            try:
                return await self._fetch_json(self._t_url(host), params)
            except Exception as exc:
                last_exc = exc
        raise last_exc  # type: ignore[misc]

    # ------------------------------------------------------------------
    async def translate_chunk(self, text: str, src: str, dest: str) -> EngineResult:
        data = await self._request_one(text, src, dest)

        # shape: [["translated", "src_lang"]] or [["translated", "src", null, ...]]
        if isinstance(data, list):
            if data and isinstance(data[0], list):
                first = data[0]
                out_text = first[0] if len(first) > 0 and isinstance(first[0], str) else ""
                out_src = first[1] if len(first) > 1 and isinstance(first[1], str) else src
                if len(data) > 1:
                    # multiple sentences -> join all translated parts
                    parts = []
                    for row in data:
                        if isinstance(row, list) and row and isinstance(row[0], str):
                            parts.append(row[0])
                    out_text = "".join(parts) or out_text
                return EngineResult(text=out_text, src=out_src if out_src else src)
            if data and isinstance(data[0], str):
                # shape: ["translated"] when src is specified
                return EngineResult(text=data[0], src=src)
        raise BadRequestError("dict-chrome-ex: unexpected payload shape")

    # ------------------------------------------------------------------
    async def detect_chunk(self, text: str) -> Tuple[str, float]:
        data = await self._request_one(text, "auto", "en")
        if isinstance(data, list) and data and isinstance(data[0], list):
            row = data[0]
            lang = row[1] if len(row) > 1 and isinstance(row[1], str) else ""
            return lang, 0.0
        if isinstance(data, list) and data and isinstance(data[0], str):
            return "", 0.0
        raise BadRequestError("dict-chrome-ex: unexpected payload shape")

    # ------------------------------------------------------------------
    async def translate_batch(self, texts: List[str], src: str, dest: str) -> List[EngineResult]:
        """Native batching: one request for up to ~30 short texts.

        Live-verified: repeated ``q`` parameters return a parallel array
        ``[[t1, s1], [t2, s2], ...]``. Falls back to per-text requests on
        any shape mismatch.
        """
        if not texts:
            return []
        params: List[Tuple[str, str]] = [
            ("client", "dict-chrome-ex"),
            ("sl", src),
            ("tl", dest),
        ]
        for t in texts:
            params.append(("q", t))
        data = await self._fetch_json(self._t_url(DICT_HOSTS[0]), params)
        if (
            isinstance(data, list)
            and len(data) == len(texts)
            and all(isinstance(r, list) and r and isinstance(r[0], str) for r in data)
        ):
            results = []
            for row in data:
                s = row[1] if len(row) > 1 and isinstance(row[1], str) else src
                results.append(EngineResult(text=row[0], src=s or src))
            return results
        # shape mismatch -> per-item fallback
        out = []
        for t in texts:
            out.append(await self.translate_chunk(t, src, dest))
        return out
