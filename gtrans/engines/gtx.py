"""Primary engine: the ``translate_a/single`` endpoint with ``client=gtx``.

Returns rich data: sentence-level translation segments, source text echo,
pronunciation/romanization, all-translations, synonyms, definitions and
examples. Works without any reverse-engineered token (the endpoint accepts
the dummy ``tk=xxxx``), which eliminates the entire class of
``TokenAcquirer``/TKK failures that plagued py-googletrans (issues
#234, #263, #272, #304, #317, #329 ...).
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

import httpx

from gtrans.engines.base import (
    BaseEngine,
    EngineResult,
    GTX_HOSTS,
    SAFE_TEXT_LIMIT,
)
from gtrans.utils import safe_json_loads

# slot names for the top-level array returned by /translate_a/single
SLOT_NAMES = {
    0: "translation",
    1: "all-translations",
    2: "src",
    5: "possible-translations",
    6: "confidence",
    7: "possible-mistakes",
    8: "language",
    11: "synonyms",
    12: "definitions",
    13: "examples",
    14: "see-also",
}

# scripts that Google romanizes (anything else -> no pronunciation row)
_ROMANIZED_PREFIXES = ("zh", "ja", "ko", "ru", "uk", "bg", "el", "he", "iw",
                       "ar", "fa", "hi", "th", "kn", "ta", "te", "ml", "kn",
                       "gu", "pa", "bn", "mr", "ne", "si", "my", "km", "lo",
                       "ka", "hy", "am", "ti", "bo", "dv", "ur", "ps", "sd",
                       "uga", "yue")


def _same_script(src: str, dest: str) -> bool:
    """True when neither side is a language Google romanizes.

    Used for the pronunciation fallback: en->es has no romanization row,
    so we surface the translated text (py-googletrans behaviour).
    """
    for code in (src, dest):
        base = code.split("-")[0]
        if base in _ROMANIZED_PREFIXES:
            return False
    return True


class GtxEngine(BaseEngine):
    name = "gtx"

    def _single_url(self, host: str) -> str:
        return f"https://{host}/translate_a/single"

    def _build_params(self, text: str, src: str, dest: str, dt: List[str]) -> List[Tuple[str, str]]:
        return [
            ("client", "gtx"),
            ("sl", src),
            ("tl", dest),
            ("hl", dest),
            ("dt", "t"),
            *[("dt", d) for d in dt],
            ("ie", "UTF-8"),
            ("oe", "UTF-8"),
            ("otf", "1"),
            ("ssel", "0"),
            ("tsel", "0"),
            ("tk", "xxxx"),
            ("q", text),
        ]

    async def _request(self, text: str, src: str, dest: str, dt: List[str]) -> Any:
        """Request with host rotation between attempts."""
        last_exc: Optional[Exception] = None
        hosts = list(GTX_HOSTS)
        for attempt in range(self.max_retries + 1):
            host = hosts[attempt % len(hosts)]
            try:
                return await self._fetch_json(
                    self._single_url(host), self._build_params(text, src, dest, dt)
                )
            except Exception as exc:  # rotate host, retry
                last_exc = exc
        raise last_exc  # type: ignore[misc]

    # ------------------------------------------------------------------
    async def translate_chunk(self, text: str, src: str, dest: str) -> EngineResult:
        dt = ["bd", "rm", "ss", "at", "ex", "ld", "md", "qca", "rw"]
        data = await self._request(text, src, dest, dt)
        if not isinstance(data, list) or not data:
            raise BadRequestError("gtx: unexpected payload shape")

        segments = data[0] if isinstance(data[0], list) else []
        translated_parts: List[str] = []
        origin_parts: List[str] = []
        pron_parts: List[str] = []
        trailing_pron: Optional[str] = None
        for seg in segments:
            if not isinstance(seg, list) or not seg:
                continue
            if isinstance(seg[0], str):
                translated_parts.append(seg[0])
            if len(seg) > 1 and isinstance(seg[1], str):
                origin_parts.append(seg[1])
            # per-segment slot 3 = phonetic spelling of the *source* side
            if len(seg) > 3 and isinstance(seg[3], str):
                pron_parts.append(seg[3])

        # The trailing row [[.. ]] romanizes whichever side is non-Latin,
        # but its position differs by direction: index 3 for zh->en style
        # responses, index 2 for en->zh style (live-verified both ways).
        if isinstance(segments, list) and segments:
            last = segments[-1]
            if isinstance(last, list):
                for idx in (3, 2):
                    if len(last) > idx and isinstance(last[idx], str) and last[idx]:
                        trailing_pron = last[idx]
                        break

        # prefer the trailing romanization (of the non-Latin side) over
        # per-segment source phonetics
        pron = trailing_pron or ("".join(pron_parts) or None)

        detected_src = data[2] if len(data) > 2 and isinstance(data[2], str) else src
        if detected_src == "auto":
            detected_src = src

        # parity with py-googletrans: for same-script languages Google
        # returns no romanization; fall back to the translated text so
        # `pronunciation` is not None for e.g. en -> es (issue #175).
        if pron is None and _same_script(detected_src, dest):
            pron = "".join(translated_parts) or None

        extra: Dict[str, Any] = {}
        for idx, slot_name in SLOT_NAMES.items():
            if idx < len(data):
                extra[slot_name] = data[idx]

        # confidence of detection comes from slot 6
        confidence = data[6] if len(data) > 6 and isinstance(data[6], (int, float)) else None
        if confidence is not None:
            extra["confidence"] = confidence

        return EngineResult(
            text="".join(translated_parts),
            src=detected_src,
            pronunciation=pron,
            extra=extra,
            raw=data,
        )

    # ------------------------------------------------------------------
    async def detect_chunk(self, text: str) -> Tuple[str, float]:
        data = await self._request(text, "auto", "en", ["t"])
        try:
            lang = data[2]
            confidence = data[6]
            if not isinstance(confidence, (int, float)):
                confidence = 0.0
            if not isinstance(lang, str):
                lang = ""
        except (IndexError, TypeError):
            lang, confidence = "", 0.0
        return lang, float(confidence)
