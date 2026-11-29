"""gtrans API server — FastAPI app exposing the self-healing translator.

Endpoints (all under /v1, protected by X-API-Key or ?api_key=):
    GET  /v1/health              — engine/breaker/cache status (no auth)
    GET  /v1/languages           — supported language table (no auth)
    POST /v1/translate           — translate text (any length)
    POST /v1/translate/batch     — translate many texts
    POST /v1/detect              — detect language
    GET  /v1/translate           — convenience GET variant

Configuration via environment variables (see config.py).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gtrans import __version__
from gtrans.client import AsyncTranslator
from gtrans.languages import LANGUAGES, LANGCODES, SPECIAL_CASES
from gtrans.models import (
    BadRequestError,
    EndpointBlockedError,
    LanguageNotFoundError,
    ServiceUnavailableError,
    TextTooLongError,
)
from server.config import settings
from server.webui import render_webui

app = FastAPI(
    title="gtrans API",
    description=(
        "Self-healing Google Translate API. Multi-channel engine pool with "
        "circuit breakers, automatic retry/rotation, response caching and "
        "long-text chunking."
    ),
    version=__version__,
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url=None,
)

translator: Optional[AsyncTranslator] = None

# simple in-process request metrics
_metrics = {
    "requests_total": 0,
    "requests_ok": 0,
    "requests_error": 0,
    "requests_blocked_auth": 0,
    "started_at": time.time(),
}


# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------

async def require_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
    api_key_query: Optional[str] = Query(None, alias="api_key"),
) -> str:
    """Accept the key via X-API-Key header, Bearer token or query param."""
    key = x_api_key
    if not key and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    if not key:
        key = api_key_query
    if not settings.api_keys:  # auth disabled (not recommended)
        return ""
    if key in settings.api_keys:
        return key
    _metrics["requests_blocked_auth"] += 1
    raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------

class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=0, description="Text to translate")
    dest: str = Field("en", description="Destination language code or name")
    src: str = Field("auto", description="Source language code, name or 'auto'")
    no_cache: bool = Field(False, description="Bypass the response cache")

    model_config = {"extra": "forbid"}


class BatchTranslateRequest(BaseModel):
    texts: List[str] = Field(..., min_length=1, max_length=500)
    dest: str = Field("en")
    src: str = Field("auto")
    concurrency: int = Field(8, ge=1, le=32)

    model_config = {"extra": "forbid"}


class DetectRequest(BaseModel):
    text: str = Field(..., min_length=1)

    model_config = {"extra": "forbid"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

_ERROR_STATUS = {
    LanguageNotFoundError: 400,
    TextTooLongError: 413,
    BadRequestError: 400,
    EndpointBlockedError: 503,
    ServiceUnavailableError: 503,
}


def _translate_payload(r: Any) -> Dict[str, Any]:
    return {
        "text": r.text,
        "src": r.src,
        "dest": r.dest,
        "origin": r.origin,
        "pronunciation": r.pronunciation,
        "extra_data": _sanitize_extra(r.extra_data),
        "chunks": r.chunks,
        "engine": r.engine,
        "cached": r.cached,
    }


def _sanitize_extra(extra: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Keep the useful slots, drop noisy duplicates of the full payload."""
    if not extra:
        return {}
    keep = (
        "all-translations",
        "possible-translations",
        "confidence",
        "possible-mistakes",
        "synonyms",
        "definitions",
        "examples",
        "see-also",
        "language",
    )
    out = {k: v for k, v in extra.items() if k in keep and v is not None}
    return out


async def _get_translator() -> AsyncTranslator:
    global translator
    if translator is None:
        translator = AsyncTranslator(
            timeout=settings.upstream_timeout,
            cache_ttl=settings.cache_ttl,
            cache_maxsize=settings.cache_maxsize,
            rate=settings.rate_limit,
            rate_burst=settings.rate_burst,
            max_retries=settings.max_retries,
            proxy=settings.proxy or None,
        )
    return translator


def _handle_error(exc: Exception) -> HTTPException:
    for etype, status in _ERROR_STATUS.items():
        if isinstance(exc, etype):
            return HTTPException(status_code=status, detail=str(exc))
    return HTTPException(status_code=500, detail=f"internal error: {exc}")


@app.middleware("http")
async def _count_requests(request: Request, call_next):
    _metrics["requests_total"] += 1
    response = await call_next(request)
    if response.status_code < 400:
        _metrics["requests_ok"] += 1
    else:
        _metrics["requests_error"] += 1
    response.headers["X-gtrans-Version"] = __version__
    return response


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@app.get("/v1/health", tags=["meta"])
async def health() -> Dict[str, Any]:
    """Liveness + engine health snapshot."""
    t = await _get_translator()
    snap = t.snapshot()
    snap["version"] = __version__
    snap["metrics"] = dict(_metrics)
    any_closed = any(e["breaker"]["state"] != "open" for e in snap["engines"])
    snap["status"] = "healthy" if any_closed else "degraded"
    return snap


@app.get("/v1/languages", tags=["meta"])
async def languages() -> Dict[str, Any]:
    """Supported languages: code -> name, plus name -> code lookup."""
    return {
        "count": len(LANGUAGES),
        "languages": LANGUAGES,
        "langcodes": LANGCODES,
        "special_cases": SPECIAL_CASES,
    }


@app.post("/v1/translate", tags=["translate"])
async def translate_post(
    body: TranslateRequest, key: str = Depends(require_api_key)
) -> Dict[str, Any]:
    t = await _get_translator()
    try:
        kwargs = {"no_cache": True} if body.no_cache else {}
        r = await t.translate(body.text, dest=body.dest, src=body.src, **kwargs)
        return _translate_payload(r)
    except HTTPException:
        raise
    except Exception as exc:
        raise _handle_error(exc)


@app.get("/v1/translate", tags=["translate"])
async def translate_get(
    text: str = Query(..., description="Text to translate"),
    dest: str = Query("en"),
    src: str = Query("auto"),
    key: str = Depends(require_api_key),
) -> Dict[str, Any]:
    t = await _get_translator()
    try:
        r = await t.translate(text, dest=dest, src=src)
        return _translate_payload(r)
    except HTTPException:
        raise
    except Exception as exc:
        raise _handle_error(exc)


@app.post("/v1/translate/batch", tags=["translate"])
async def translate_batch(
    body: BatchTranslateRequest, key: str = Depends(require_api_key)
) -> Dict[str, Any]:
    t = await _get_translator()
    results = await t.translate_batch(
        body.texts, dest=body.dest, src=body.src, concurrency=body.concurrency
    )
    return {"results": [_translate_payload(r) for r in results]}


@app.post("/v1/detect", tags=["detect"])
async def detect(
    body: DetectRequest, key: str = Depends(require_api_key)
) -> Dict[str, Any]:
    t = await _get_translator()
    try:
        d = await t.detect(body.text)
        return {"lang": d.lang, "confidence": d.confidence}
    except Exception as exc:
        raise _handle_error(exc)


# ---------------------------------------------------------------------------
# built-in WebUI (no auth needed to load the page; it asks for the key)
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def webui() -> HTMLResponse:
    return HTMLResponse(render_webui())


@app.get("/webui", response_class=HTMLResponse, include_in_schema=False)
async def webui_alias() -> HTMLResponse:
    return HTMLResponse(render_webui())


@app.get("/openapi.json", include_in_schema=False)
async def openapi_override() -> JSONResponse:
    """Minimal OpenAPI without auth details leaking key names."""
    from fastapi.openapi.utils import get_openapi

    spec = get_openapi(title=app.title, version=app.version, routes=app.routes)
    spec["components"]["securitySchemes"] = {
        "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"}
    }
    spec["security"] = [{"ApiKeyAuth": []}]
    return JSONResponse(spec)


@app.on_event("shutdown")
async def _shutdown() -> None:
    global translator
    if translator is not None:
        await translator.aclose()
        translator = None


def create_app() -> FastAPI:
    """Factory used by the uvicorn entrypoint."""
    return app


app = create_app()
