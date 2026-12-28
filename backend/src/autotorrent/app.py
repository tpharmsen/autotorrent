"""Application factory."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from autotorrent.api import auth, catalog, library
from autotorrent.api.deps import check_origin, require_login
from autotorrent.config import Settings, get_settings
from autotorrent.errors import AutoTorrentError
from autotorrent.migrate import migrate
from autotorrent.services import Services, open_services

logger = logging.getLogger(__name__)
IDLE_STREAM_SECONDS = 10 * 60

_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: https://image.tmdb.org; "
        "media-src 'self' blob:; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
        "frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    # YouTube embeds refuse to play without a referrer.
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


async def _maintenance(services: Services) -> None:
    while True:
        try:
            await services.streams.stop_idle(IDLE_STREAM_SECONDS)
            await services.library.enforce_limit()
        except AutoTorrentError as exc:
            logger.warning("Maintenance skipped: %s", exc)
        except Exception:
            logger.exception("Maintenance failed")
        await asyncio.sleep(services.settings.cleanup_interval_seconds)


def _serve_frontend(app: FastAPI, directory: Path) -> None:
    app.mount("/assets", StaticFiles(directory=directory / "assets"), name="assets")
    root = directory.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            return FileResponse(file)
        # Unknown paths belong to the client-side router.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()
    logging.basicConfig(
        level=config.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # httpx logs full URLs at INFO, which would include the Torznab API key.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(migrate, config.data_dir / "autotorrent.db")
        async with open_services(config) as services:
            app.state.services = services
            maintenance = asyncio.create_task(_maintenance(services))
            try:
                yield
            finally:
                maintenance.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await maintenance

    app = FastAPI(
        title="AutoTorrent", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.exception_handler(AutoTorrentError)
    async def handle_error(_request: Request, exc: AutoTorrentError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/api/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router, prefix="/api")
    private = APIRouter(prefix="/api", dependencies=[Depends(require_login), Depends(check_origin)])
    private.include_router(catalog.router)
    private.include_router(library.router)
    app.include_router(private)

    if config.frontend_dir:
        _serve_frontend(app, config.frontend_dir)
    return app
