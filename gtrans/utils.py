"""Internal utilities: JSON repair, language normalization, chunking."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from gtrans.languages import EXTRA_ACCEPTED_CODES, LANGCODES, LANGUAGES, SPECIAL_CASES
from gtrans.models import LanguageNotFoundError

# Google occasionally returns JSON with bare commas (empty array slots) or
# NaN/Infinity literals. Repair those before parsing.
_RE_NAN = re.compile(r"(?<![\"\w])(NaN|-?Infinity)(?![\"\w])")

# case-insensitive lookups (API codes are mixed-case: zh-CN, ber-Latn ...)
_LOWER_LANGUAGES = {k.lower(): k for k in LANGUAGES}
_LOWER_SPECIAL = {k.lower(): v for k, v in SPECIAL_CASES.items()}
_LOWER_LANGCODES = {k.lower(): v for k, v in LANGCODES.items()}


def repair_json(original: str) -> str:
    """Best-effort repair of Google's slightly-off JSON.

    The endpoints normally return valid JSON, but under load (or when a
    request is half-rejected) the payload can contain `,,` / `[,` holes and
    bare NaN literals. This restores them to ``null`` / ``NaN``-as-string so
    ``json.loads`` succeeds. Content inside double quotes is preserved.
    """
    # protect quoted strings
    saved: List[str] = []

    def _stash(m: "re.Match[str]") -> str:
        saved.append(m.group(0))
        return f"\x00{len(saved) - 1}\x00"

    text = re.sub(r'"(?:[^"\\]|\\.)*"', _stash, original)

    text = text.replace("[,", "[null,").replace(",,", ",null,")
    while ",,]" in text or "[,]" in text:  # defensive
        text = text.replace(",]", ",null]").replace("[,", "[null,")
    text = _RE_NAN.sub("null", text)

    # restore quoted strings
    def _unstash(m: "re.Match[str]") -> str:
        return saved[int(m.group(1))]

    return re.sub("\x00(\\d+)\x00", _unstash, text)


def safe_json_loads(original: str) -> Any:
    """``json.loads`` with :func:`repair_json` as fallback."""
    import json

    try:
        return json.loads(original)
    except ValueError:
        return json.loads(repair_json(original))


def normalize_lang(value: str, kind: str = "language") -> str:
    """Normalize a language code or name to an API-accepted code.

    Accepts case-insensitive codes (``ZH-CN``), names (``spanish``) and
    legacy aliases (``zh``, ``iw``, ``pt-BR`` ...). Raises
    :class:`LanguageNotFoundError` for unknown values.
    """
    if not value or not isinstance(value, str):
        raise LanguageNotFoundError(repr(value), kind)
    v = value.strip()
    if v.lower() in ("auto", "detect", ""):
        return "auto"
    low = v.lower()

    # exact code
    if low in LANGUAGES or low in SPECIAL_CASES or low in EXTRA_ACCEPTED_CODES:
        return SPECIAL_CASES.get(low, low)

    # try base code before regional suffix (zh-Hans -> zh-CN).
    # A hyphenated code is only honored when either the full code is known
    # (zh-CN, ber-Latn) or it maps via SPECIAL_CASES (pt-BR -> pt);
    # unknown suffixes like "no-such-lang" must NOT silently match the
    # base code ("no" = Norwegian) — that hides user typos.
    exact = _LOWER_LANGUAGES.get(low)
    if exact is not None:
        return exact  # canonical mixed-case key (zh-CN, ber-Latn, ...)
    if low in _LOWER_SPECIAL:
        return _LOWER_SPECIAL[low]
    if "-" in low:
        special = _LOWER_SPECIAL.get(low)
        if special:
            return special
        # regional variant like fr-CA / en-GB / zh-Hans: accept when the
        # base is a known language AND the suffix looks like a region or
        # script (2-4 letters). "no-such-lang" (suffix too long) is
        # rejected so typos don't silently become Norwegian.
        base, _, suffix = low.partition("-")
        if suffix and len(suffix) <= 4 and suffix.isalpha():
            base_exact = _LOWER_LANGUAGES.get(base)
            if base_exact is not None:
                return base_exact
            if base in _LOWER_SPECIAL:
                return _LOWER_SPECIAL[base]
        raise LanguageNotFoundError(value, kind)

    # try language name (case-insensitive)
    code = _LOWER_LANGCODES.get(low)
    if code is not None:
        return code

    raise LanguageNotFoundError(value, kind)


def split_chunks(text: str, limit: int) -> Iterator[str]:
    """Split *text* into chunks of at most *limit* characters.

    Splits on paragraph, then sentence, then word boundaries so translated
    output stays naturally joined; falls back to hard cuts for pathological
    input (no separators at all).
    """
    if len(text) <= limit:
        yield text
        return

    para_sep = "\n"
    # 1) split by paragraphs
    paragraphs = text.split(para_sep)
    buf = ""
    for para in paragraphs:
        candidate = (buf + "\n" + para) if buf else para
        if len(candidate) <= limit:
            buf = candidate
            continue
        if buf:
            yield buf
            buf = ""
        if len(para) <= limit:
            buf = para
            continue
        # 2) paragraph itself too long -> split by sentences
        for sent in _split_sentences(para):
            cand = (buf + " " + sent).strip() if buf else sent
            if len(cand) <= limit:
                buf = cand
                continue
            if buf:
                yield buf
                buf = ""
            if len(sent) <= limit:
                buf = sent
                continue
            # 3) sentence too long -> split by words
            word_chunks = _split_words(sent, limit)
            for j, word_chunk in enumerate(word_chunks):
                if j == 0 and not buf:
                    buf = word_chunk
                    continue
                cand = (buf + " " + word_chunk).strip() if buf else word_chunk
                if len(cand) <= limit:
                    buf = cand
                    continue
                if buf:
                    yield buf
                buf = word_chunk
    if buf:
        yield buf


_SENT_END = re.compile(r"(?<=[.!?。！？…])\s+")


def _split_sentences(para: str) -> List[str]:
    return [s for s in _SENT_END.split(para) if s]


def _split_words(sent: str, limit: int) -> List[str]:
    words = sent.split(" ")
    out: List[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w) if cur else w
        if len(cand) <= limit:
            cur = cand
            continue
        if cur:
            out.append(cur)
            cur = ""
        # single word longer than the limit -> hard cut
        while len(w) > limit:
            out.append(w[:limit])
            w = w[limit:]
        cur = w
    if cur:
        out.append(cur)
    return out
