"""Exceptions raised by gtrans (re-exported from models for convenience)."""

from gtrans.models import (
    BadRequestError,
    EndpointBlockedError,
    LanguageNotFoundError,
    ServiceUnavailableError,
    TextTooLongError,
    TranslationError,
)

__all__ = [
    "TranslationError",
    "EndpointBlockedError",
    "ServiceUnavailableError",
    "LanguageNotFoundError",
    "TextTooLongError",
    "BadRequestError",
]
