# ==============================================================================
# QUICKCHEX HRMS BACKEND - EXCEPTIONS.PY
# Path: Attendance-portal/backend/app/core/exceptions.py
# Purpose: Centralized domain exceptions, global FastAPI error handlers, and
#          rotating file error logging so unhandled crashes never leak raw tracebacks.
# ==============================================================================

import logging
import os
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException


def _is_production() -> bool:
    """Checks whether the backend is running in production mode."""
    return os.getenv("APP_ENV", "development").strip().lower() in {"prod", "production"}


def setup_error_logger() -> logging.Logger:
    """Configures a rotating file logger for unhandled backend exceptions."""
    logger = logging.getLogger("hrms.exceptions")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    backend_root = Path(__file__).resolve().parents[2]
    log_dir = backend_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        log_dir / "hrms_errors.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.ERROR)
    stream_handler.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(stream_handler)
    return logger


error_logger = setup_error_logger()


class AppError(Exception):
    """Base application exception for clean business-rule error responses."""

    def __init__(self, message: str, status_code: int = 400, error_code: str = "APP_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Requested resource not found"):
        super().__init__(message=message, status_code=404, error_code="NOT_FOUND")


class ConflictError(AppError):
    """Raised when a request conflicts with existing data or state."""

    def __init__(self, message: str = "Resource conflict"):
        super().__init__(message=message, status_code=409, error_code="CONFLICT")


class PermissionDeniedError(AppError):
    """Raised when the user lacks permission for the requested action."""

    def __init__(self, message: str = "You do not have permission to perform this action"):
        super().__init__(message=message, status_code=403, error_code="FORBIDDEN")


def _format_validation_detail(exc: RequestValidationError) -> str:
    """Formats Pydantic validation errors into a single human-readable string."""
    parts = []
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", []) if x != "body"]
        field = ".".join(loc) if loc else "request"
        msg = err.get("msg", "Invalid value")
        parts.append(f"{field}: {msg}")
    return "; ".join(parts) if parts else "Invalid request payload."


def _build_500_response(
    request: Request,
    error_code: str,
    prod_message: str,
    exc: Exception,
) -> JSONResponse:
    """Logs full traceback with a correlation ID and returns a safe JSON 500."""
    error_id = uuid.uuid4().hex[:8].upper()
    error_logger.exception(
        f"[{error_id}] {error_code} on {request.method} {request.url.path}: {exc}"
    )
    detail = prod_message if _is_production() else f"{prod_message} ({exc})"
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"{detail} [Ref: {error_id}]",
            "error_code": error_code,
            "error_id": error_id,
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Registers global exception handlers on the FastAPI application instance."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error_code": exc.error_code},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code >= 500:
            error_logger.error(
                f"HTTP {exc.status_code} on {request.method} {request.url.path}: {exc.detail}"
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "detail": _format_validation_detail(exc),
                "error_code": "VALIDATION_ERROR",
                "errors": jsonable_encoder(exc.errors()),
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_sqlalchemy_error(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        return _build_500_response(
            request=request,
            error_code="DATABASE_ERROR",
            prod_message="A database error occurred while processing your request.",
            exc=exc,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return _build_500_response(
            request=request,
            error_code="INTERNAL_SERVER_ERROR",
            prod_message="An unexpected server error occurred.",
            exc=exc,
        )
