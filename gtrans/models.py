"""Result models returned by :class:`gtrans.Translator`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Detected:
    """Language detection result.

    :param lang: detected language code (e.g. ``ko``).
    :param confidence: detection confidence between 0 and 1.
    """

    lang: str = ""
    confidence: float = 0.0

    def __str__(self) -> str:  # pragma: no cover - debug helper
        return f"Detected(lang={self.lang}, confidence={self.confidence})"


@dataclass
class Translated:
    """Translation result.

    Attributes mirror the classic googletrans object so existing code keeps
    working, with a few additions:

    - ``raw`` — the raw parsed JSON payload (replaces ``extra_data``).
    - ``chunks`` — how many HTTP requests were needed (auto-chunking).
    - ``engine`` — which channel served the request (e.g. ``gtx-rich``).
    - ``cached`` — True when served from the response cache.
    """

    src: str = "auto"
    dest: str = "en"
    origin: str = ""
    text: str = ""
    pronunciation: Optional[str] = None
    extra_data: Dict[str, Any] = field(default_factory=dict)
    chunks: int = 1
    engine: Optional[str] = None
    cached: bool = False
    raw: Optional[Any] = None

    # --- convenience properties -------------------------------------
    @property
    def synonyms(self) -> List[Any]:
        return self.extra_data.get("synonyms") or []

    @property
    def definitions(self) -> List[Any]:
        return self.extra_data.get("definitions") or []

    @property
    def examples(self) -> List[Any]:
        return self.extra_data.get("examples") or []

    @property
    def detected_lang(self) -> str:
        return self.src

    def __str__(self) -> str:  # pragma: no cover - debug helper
        return (
            f"Translated(src={self.src}, dest={self.dest}, "
            f"text={self.text!r}, pronunciation={self.pronunciation!r})"
        )


class TranslationError(Exception):
    """Base class for all gtrans errors."""


class EndpointBlockedError(TranslationError):
    """Every channel reported the Google 'Sorry...' block page.

    This usually means the egress IP is on Google's temporary blocklist;
    the client has already rotated through every channel and host.
    """


class ServiceUnavailableError(TranslationError):
    """All channels are open-circuit or returned hard failures."""


class LanguageNotFoundError(TranslationError):
    """Invalid source/destination language code or name."""

    def __init__(self, value: str, kind: str = "language"):
        super().__init__(f"Unsupported {kind}: {value!r}")
        self.value = value
        self.kind = kind


class TextTooLongError(TranslationError):
    """Text exceeds the maximum length after chunking."""


class BadRequestError(TranslationError):
    """Google rejected the request as invalid (HTTP 4xx other than blocks)."""
