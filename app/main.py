"""FastAPI application entry point."""
from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import (
    AppError,
    app_error_handler,
    http_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.core.lifespan import create_lifespan
from app.core.logging import configure_logging
from app.core.middleware import (
    REQUEST_ERROR_TOTALS,
    REQUEST_LATENCY_MS,
    REQUEST_TOTALS,
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.db.health import check_database
from app.db.session import engine

configure_logging()


def create_app(database_initializer=None) -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        lifespan=create_lifespan(database_initializer),
    )

    if settings.trusted_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    if settings.ENABLE_HTTPS_REDIRECT:
        app.add_middleware(HTTPSRedirectMiddleware)

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=(
            None
            if settings.is_production
            else r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?"
        ),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.get("/health", tags=["meta"])
    async def health():
        database_ok = await check_database(engine)
        return {
            "status": "ok",
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT.value,
            "database": "ok" if database_ok else "unavailable",
        }

    @app.get("/metrics", tags=["meta"])
    async def metrics():
        lines = [
            "# HELP pos_http_requests_total Total HTTP requests by method, path, and status.",
            "# TYPE pos_http_requests_total counter",
        ]
        for key, count in sorted(REQUEST_TOTALS.items()):
            method, path, status_code = key.split(":", 2)
            lines.append(
                f'pos_http_requests_total{{method="{method}",path="{path}",status="{status_code}"}} {count}'
            )
        lines.extend(
            [
                "# HELP pos_http_request_errors_total Total HTTP 5xx requests by method, path, and status.",
                "# TYPE pos_http_request_errors_total counter",
            ]
        )
        for key, count in sorted(REQUEST_ERROR_TOTALS.items()):
            method, path, status_code = key.split(":", 2)
            lines.append(
                f'pos_http_request_errors_total{{method="{method}",path="{path}",status="{status_code}"}} {count}'
            )
        lines.extend(
            [
                "# HELP pos_http_request_latency_ms_total Cumulative HTTP latency in milliseconds.",
                "# TYPE pos_http_request_latency_ms_total counter",
            ]
        )
        for key, total_ms in sorted(REQUEST_LATENCY_MS.items()):
            method, path, status_code = key.split(":", 2)
            lines.append(
                f'pos_http_request_latency_ms_total{{method="{method}",path="{path}",status="{status_code}"}} {total_ms:.2f}'
            )
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
