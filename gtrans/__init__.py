"""
gtrans — a modern, self-healing Google Translate client.

Successor to py-googletrans, rebuilt around a multi-channel engine pool with
circuit breakers, automatic retry/rotation, response caching, rate limiting
and automatic long-text chunking. No reverse-engineered token scraping:
all channels use the public `client=gtx` / `client=dict-chrome-ex`
endpoints that accept the dummy token `xxxx`.
"""

from gtrans.version import __version__
from gtrans.client import Translator, AsyncTranslator, SyncTranslator
from gtrans.models import Translated, Detected, TranslationError
from gtrans.languages import LANGUAGES, LANGCODES, SPECIAL_CASES

__all__ = [
    "__version__",
    "Translator",
    "AsyncTranslator",
    "SyncTranslator",
    "Translated",
    "Detected",
    "TranslationError",
    "LANGUAGES",
    "LANGCODES",
    "SPECIAL_CASES",
]
