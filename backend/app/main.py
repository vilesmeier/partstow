"""FastAPI application factory and same-origin SPA serving."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.errors import register_exception_handlers
from app.api.openapi import API_DESCRIPTION, API_TAGS, install_openapi
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.db import Database
from app.core.logging import configure_logging
from app.core.middleware import (
    AccessLogMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.modules.auth.oidc import OidcService
from app.modules.auth.service import AuthService
from app.modules.auth.token_service import ApiTokenService
from app.modules.external.service import ExternalService

logger = logging.getLogger("partstow.app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    database = Database(settings)
    auth_service = AuthService(database, settings)
    token_service = ApiTokenService(database)
    oidc_service = OidcService(database, settings, auth_service)
    external_service = ExternalService(database, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "application_started",
            extra={"version": __version__, "database": database.dialect_name},
        )
        try:
            yield
        finally:
            database.dispose()

    app = FastAPI(
        title="PartStow API",
        version=__version__,
        description=API_DESCRIPTION,
        openapi_tags=API_TAGS,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.auth_service = auth_service
    app.state.token_service = token_service
    app.state.oidc_service = oidc_service
    app.state.external_service = external_service

    register_exception_handlers(app)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestContextMiddleware)
    if settings.trusted_proxies_list:
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        app.add_middleware(
            ProxyHeadersMiddleware,
            trusted_hosts=list(settings.trusted_proxies_list),
        )
    app.include_router(api_router)
    install_openapi(app)

    _configure_frontend(app, settings)
    return app


def _configure_frontend(app: FastAPI, settings: Settings) -> None:
    dist = settings.frontend_dist
    if dist is not None:
        dist = dist.expanduser().resolve()
    if dist is not None and not dist.is_dir():
        logger.warning("frontend_dist_missing", extra={"path": str(dist)})
        dist = None
    assets = dist / "assets" if dist is not None else None
    if assets is not None and assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if dist is None:
            raise HTTPException(
                status_code=404,
                detail="Frontend assets are not installed; use the Vite development server",
            )
        candidate = (dist / full_path).resolve()
        if candidate.is_relative_to(dist) and candidate.is_file():
            return FileResponse(candidate)
        index_file = dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})
        raise HTTPException(status_code=404, detail="Frontend entry point not found")
