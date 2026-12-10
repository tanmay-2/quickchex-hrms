# ==============================================================================
# QUICKCHEX HRMS BACKEND - EXCEPTIONS.PY
# Path: Attendance-portal/backend/app/core/exceptions.py
# Purpose: Centralized domain exceptions, global FastAPI error handlers, and
#          rotating file error logging so unhandled crashes never leak raw tracebacks.
# Connects to: FastAPI app (registered in app/main.py via register_exception_handlers),
#              SQLAlchemy (SQLAlchemyError), and Attendance-portal/backend/logs/hrms_errors.log.
# ==============================================================================

# Standard library imports for logging, paths, environment flags, and correlation IDs
import logging
import os
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

# FastAPI, Starlette, and SQLAlchemy exception/response classes
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException


# Checks the APP_ENV variable to decide whether error details should be hidden in production.
# Inputs: none (reads os.environ). Output: bool (True in prod/production, False otherwise).
def _is_production() -> bool:
    """Checks whether the backend is running in production mode."""
    return os.getenv("APP_ENV", "development").strip().lower() in {"prod", "production"}


# Initializes a singleton rotating file + console logger for backend errors.
# Inputs: none. Output: configured logging.Logger instance ("hrms.exceptions").
def setup_error_logger() -> logging.Logger:
    """Configures a rotating file logger for unhandled backend exceptions."""
    logger = logging.getLogger("hrms.exceptions")
    # Avoid attaching duplicate handlers if called more than once
    if logger.handlers:
        return logger

    # Resolve backend/logs directory and ensure it exists
    logger.setLevel(logging.INFO)
    backend_root = Path(__file__).resolve().parents[2]
    log_dir = backend_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Write WARNING+ logs to a rotating file (5 MB max, 5 backups)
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

    # Mirror ERROR+ logs to stderr/console for container or terminal visibility
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.ERROR)
    stream_handler.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(stream_handler)
    return logger


# Module-level logger instance used by the global exception handlers
error_logger = setup_error_logger()


# Base custom exception carrying HTTP status code and machine-readable error code.
# Inputs: message (str), status_code (int), error_code (str). Output: AppError instance.
class AppError(Exception):
    """Base application exception for clean business-rule error responses."""

    # Stores error message, HTTP status code, and application error code.
    # Inputs: message (str), status_code (int), error_code (str). Output: None.
    def __init__(self, message: str, status_code: int = 400, error_code: str = "APP_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


# Domain exception for missing records (maps to HTTP 404).
# Inputs: message (str). Output: NotFoundError instance.
class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    # Initializes a 404 NotFoundError with a default or custom message.
    # Inputs: message (str). Output: None.
    def __init__(self, message: str = "Requested resource not found"):
        super().__init__(message=message, status_code=404, error_code="NOT_FOUND")


# Domain exception for conflicting state or duplicate records (maps to HTTP 409).
# Inputs: message (str). Output: ConflictError instance.
class ConflictError(AppError):
    """Raised when a request conflicts with existing data or state."""

    # Initializes a 409 ConflictError with a default or custom message.
    # Inputs: message (str). Output: None.
    def __init__(self, message: str = "Resource conflict"):
        super().__init__(message=message, status_code=409, error_code="CONFLICT")


# Domain exception for unauthorized or forbidden actions (maps to HTTP 403).
# Inputs: message (str). Output: PermissionDeniedError instance.
class PermissionDeniedError(AppError):
    """Raised when the user lacks permission for the requested action."""

    # Initializes a 403 PermissionDeniedError with a default or custom message.
    # Inputs: message (str). Output: None.
    def __init__(self, message: str = "You do not have permission to perform this action"):
        super().__init__(message=message, status_code=403, error_code="FORBIDDEN")


# Converts Pydantic RequestValidationError items into one readable summary message.
# Inputs: exc (RequestValidationError). Output: formatted str listing failing fields.
def _format_validation_detail(exc: RequestValidationError) -> str:
    """Formats Pydantic validation errors into a single human-readable string."""
    parts = []
    # Collect field path and error message for each validation failure
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", []) if x != "body"]
        field = ".".join(loc) if loc else "request"
        msg = err.get("msg", "Invalid value")
        parts.append(f"{field}: {msg}")
    return "; ".join(parts) if parts else "Invalid request payload."


# Logs an unexpected/DB exception with a short reference ID and returns a safe JSON 500 response.
# Inputs: request (Request), error_code (str), prod_message (str), exc (Exception).
# Output: JSONResponse with HTTP 500 and correlation error_id.
def _build_500_response(
    request: Request,
    error_code: str,
    prod_message: str,
    exc: Exception,
) -> JSONResponse:
    """Logs full traceback with a correlation ID and returns a safe JSON 500."""
    # Generate an 8-char correlation ID so clients can report errors without exposing internals
    error_id = uuid.uuid4().hex[:8].upper()
    error_logger.exception(
        f"[{error_id}] {error_code} on {request.method} {request.url.path}: {exc}"
    )
    # Hide raw exception text in production; include it in dev/test for easier debugging
    detail = prod_message if _is_production() else f"{prod_message} ({exc})"
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"{detail} [Ref: {error_id}]",
            "error_code": error_code,
            "error_id": error_id,
        },
    )


# Attaches global FastAPI exception handlers for AppError, HTTP, validation, DB, and unknown errors.
# Inputs: app (FastAPI application instance). Output: None.
def register_exception_handlers(app: FastAPI) -> None:
    """Registers global exception handlers on the FastAPI application instance."""

    # Handle custom AppError subclasses using their own status_code and error_code
    @app.exception_handler(AppError)
    # Formats AppError into a JSON response. Inputs: request, exc. Output: JSONResponse.
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error_code": exc.error_code},
        )

    # Handle standard HTTP exceptions and log any 5xx responses
    @app.exception_handler(StarletteHTTPException)
    # Formats StarletteHTTPException into JSON and logs 5xx errors. Inputs: request, exc. Output: JSONResponse.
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

    # Handle Pydantic request validation failures with HTTP 422 and field-level details
    @app.exception_handler(RequestValidationError)
    # Formats validation errors into a 422 JSONResponse. Inputs: request, exc. Output: JSONResponse.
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

    # Catch SQLAlchemy database failures and return a correlated 500 response
    @app.exception_handler(SQLAlchemyError)
    # Logs SQLAlchemyError and returns a safe 500 JSONResponse. Inputs: request, exc. Output: JSONResponse.
    async def handle_sqlalchemy_error(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        return _build_500_response(
            request=request,
            error_code="DATABASE_ERROR",
            prod_message="A database error occurred while processing your request.",
            exc=exc,
        )

    # Catch-all handler for any other unhandled Python exception
    @app.exception_handler(Exception)
    # Logs unexpected exceptions and returns a safe 500 JSONResponse. Inputs: request, exc. Output: JSONResponse.
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return _build_500_response(
            request=request,
            error_code="INTERNAL_SERVER_ERROR",
            prod_message="An unexpected server error occurred.",
            exc=exc,
        )
