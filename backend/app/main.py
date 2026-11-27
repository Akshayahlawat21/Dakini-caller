"""Dakini Caller FastAPI application factory."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import AsyncIterator
import uuid

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.calls.router import router as calls_router
from app.campaigns.router import router as campaigns_router
from app.configuration.router import config_router, database_router
from app.core.config import Settings, get_settings
from app.core.errors import AppError, error_response_body
from app.core.logging import configure_logging, request_id_ctx
from app.crm.inbound_router import inbound_router as crm_inbound_router
from app.crm.router import (
    deliveries_router as crm_deliveries_router,
    integrations_router as crm_integrations_router,
)
from app.customers.router import router as customers_router
from app.database.postgres_provider import PostgresConnectionManager
from app.database.session import create_connection_manager
from app.devices.router import router as devices_router
from app.employees.router import router as employees_router
from app.health.router import router as health_router
from app.organisations.router import router as organisations_router
from app.recordings.router import router as recordings_router
from app.security.jwks import SupabaseJWTVerifier
from app.storage.router import router as storage_router
from app.transcription.router import router as transcription_router
from app.transcripts.router import router as transcripts_router


logger = logging.getLogger("dakini.api")


def create_app(
    *,
    settings: Settings | None = None,
    db_manager: PostgresConnectionManager | None = None,
    jwt_verifier: SupabaseJWTVerifier | None = None,
) -> FastAPI:
    """Create and configure the Dakini Caller FastAPI instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.dakini_log_level)

    resolved_db_manager = db_manager or create_connection_manager(cfg)
    resolved_verifier = jwt_verifier or SupabaseJWTVerifier(
        jwks_url=cfg.supabase_jwks_url,
        issuer=cfg.supabase_jwt_issuer,
        audience=cfg.supabase_jwt_audience,
        cache_ttl_seconds=cfg.jwks_cache_ttl_seconds,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = cfg
        application.state.db_manager = resolved_db_manager
        application.state.jwt_verifier = resolved_verifier
        application.state.alembic_ini_path = (
            Path(__file__).resolve().parent.parent / "alembic.ini"
        )
        try:
            resolved_db_manager.initialize()
        except Exception as exc:
            # Allow service startup so /health/live stays up and /health/ready reports 503 until DB recovers.
            logger.warning(
                "Database initialization deferred due to startup error: %s",
                type(exc).__name__,
            )
        try:
            yield
        finally:
            resolved_db_manager.dispose()

    app = FastAPI(
        title="Dakini Caller Backend API",
        version="1.0.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
        lifespan=lifespan,
    )

    app.state.settings = cfg
    app.state.db_manager = resolved_db_manager
    app.state.jwt_verifier = resolved_verifier
    app.state.alembic_ini_path = Path(__file__).resolve().parent.parent / "alembic.ini"

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Device-Id",
            "Idempotency-Key",
            "X-Request-Id",
        ],
        expose_headers=["X-Request-Id"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        req_id = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:16]}"
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = req_id
            logger.info(
                "%s %s -> %s",
                request.method,
                request.url.path,
                response.status_code,
            )
            return response
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_response_body(
                code=exc.code,
                message=exc.message,
                request_id=request_id_ctx.get(),
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=error_response_body(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                request_id=request_id_ctx.get(),
                details=exc.errors(),
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_response_body(
                code="HTTP_ERROR",
                message=str(exc.detail),
                request_id=request_id_ctx.get(),
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_response_body(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
                request_id=request_id_ctx.get(),
            ),
        )

    api_prefix = "/api/v1"
    for router in (
        health_router,
        auth_router,
        organisations_router,
        employees_router,
        devices_router,
        config_router,
        database_router,
        storage_router,
        customers_router,
        calls_router,
        recordings_router,
        transcription_router,
        transcripts_router,
        campaigns_router,
        crm_integrations_router,
        crm_deliveries_router,
        crm_inbound_router,
        audit_router,
    ):
        app.include_router(router, prefix=api_prefix)

    return app


app = create_app()
