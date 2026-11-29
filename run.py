"""Uvicorn entrypoint — single command to serve API + WebUI."""

from __future__ import annotations

import os

import uvicorn

from server.config import settings


def main() -> None:
    uvicorn.run(
        "server.app:app",
        host=settings.host,
        port=settings.port,
        workers=settings.workers,
        log_level=os.environ.get("GTRANS_LOG_LEVEL", "info"),
        access_log=os.environ.get("GTRANS_ACCESS_LOG", "0") in ("1", "true", "yes"),
    )


if __name__ == "__main__":
    main()
