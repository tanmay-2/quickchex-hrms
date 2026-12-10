# Configures the SQLAlchemy database engine, session factory, and FastAPI DB dependency.
# Connected to: PostgreSQL (Neon pooler in production) or local SQLite (`attendance.db`),
# `os` / `.env` configuration (`APP_ENV`, `DATABASE_URL`, `ALLOW_SQLITE_DEV_FALLBACK`).

# Logging, filesystem paths, SQLAlchemy engine/session helpers, and environment loading
import logging
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os
from dotenv import load_dotenv

# Use uvicorn's error logger so DB messages appear in server logs
logger = logging.getLogger("uvicorn.error")

# Load .env values without overwriting environment variables already set by the host
load_dotenv(override=False)

# Determine environment mode and database configuration flags
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV in {"prod", "production"}
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
ALLOW_SQLITE_DEV_FALLBACK = os.getenv("ALLOW_SQLITE_DEV_FALLBACK", "false").lower() in ("true", "1", "yes")

# Production safety checks: block SQLite usage or fallback flags in production
if IS_PRODUCTION and (not DATABASE_URL or DATABASE_URL.lower().startswith("sqlite")):
    raise RuntimeError("Production requires DATABASE_URL to point to PostgreSQL.")
if IS_PRODUCTION and ALLOW_SQLITE_DEV_FALLBACK:
    raise RuntimeError("ALLOW_SQLITE_DEV_FALLBACK must be disabled in production.")


# Purpose: Build the absolute SQLite file URL used for local development fallback.
# Inputs: None.
# Outputs: SQLite connection string pointing to `attendance.db`.
def _sqlite_default_url() -> str:
    """Resolves local attendance.db absolute file path for SQLite fallback."""
    db_path = (Path(__file__).resolve().parent.parent / "attendance.db").resolve()
    return f"sqlite:///{db_path}"


# Purpose: Standardize the database URL and enforce Neon's pooled endpoint when applicable.
# Inputs: `url` (str) raw database connection string.
# Outputs: Normalized connection string ready for SQLAlchemy `create_engine`.
def _normalize_database_url(url: str) -> str:
    """
    Standardizes connection string:
    1. Returns SQLite path if url is empty.
    2. Resolves relative SQLite paths to absolute paths.
    3. Rewrites Neon PostgreSQL URLs to use the pooled endpoint (-pooler.neon.tech)
       to avoid TCP handshake latency and idle connection exhaustion.
    """
    # Fall back to local SQLite path when no URL is supplied
    if not url:
        return _sqlite_default_url()
    # Resolve relative SQLite URLs to the canonical `attendance.db` path
    if url.startswith("sqlite:///"):
        path_part = url[len("sqlite:///"):]
        if not (len(path_part) > 2 and path_part[1] == ":" or path_part.startswith("/")):
            return _sqlite_default_url()

    # Rewrite direct Neon hostnames to the `-pooler` endpoint for connection pooling
    if "neon.tech" in url and "-pooler" not in url:
        import re
        pooled_url = re.sub(r'(@[a-zA-Z0-9_\-]+)(\.[a-zA-Z0-9_\.\-]+\.neon\.tech)', r'\1-pooler\2', url)
        if "-pooler" not in pooled_url:
            pooled_url = re.sub(r'(@[a-zA-Z0-9_\-]+)(\.)', r'\1-pooler\2', url, count=1)
        logger.info("[DB POOLER] Enforced Neon pooled connection endpoint (-pooler.neon.tech)")
        return pooled_url

    return url


# Purpose: Create the SQLAlchemy engine with dialect-specific connection and pool options.
# Inputs: `url` (str) normalized database connection URL.
# Outputs: Configured SQLAlchemy `Engine` instance.
def _create_engine(url: str):
    """
    Instantiates SQLAlchemy engine with database-specific optimization parameters:
    - SQLite: check_same_thread=False (allows multi-threaded FastAPI access)
    - PostgreSQL: sets Asia/Kolkata timezone, connection timeout, and connection pool recycling
    """
    # Set driver arguments for SQLite threading or PostgreSQL timeout and timezone
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif "postgresql" in url:
        connect_args["connect_timeout"] = 30
        connect_args["options"] = "-c timezone=Asia/Kolkata"

    # Base engine options with pre-ping to detect stale sockets before queries run
    engine_kwargs = {
        "echo": False,
        "pool_pre_ping": True,
        "connect_args": connect_args
    }
    # Configure bounded pooling and frequent recycling for PostgreSQL / PgBouncer
    if not url.startswith("sqlite"):
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10
        engine_kwargs["pool_timeout"] = 30
        engine_kwargs["pool_recycle"] = 120

    return create_engine(url, **engine_kwargs)


# Normalize the configured URL before connecting
DATABASE_URL = _normalize_database_url(DATABASE_URL)

# Connect to the configured database, falling back to SQLite only when explicitly allowed in dev
if DATABASE_URL:
    try:
        engine = _create_engine(DATABASE_URL)
        with engine.connect():
            if DATABASE_URL.startswith("sqlite"):
                logger.info(f"Successfully connected to local SQLite database: {DATABASE_URL}")
            else:
                logger.info("Successfully connected to primary PostgreSQL database.")
    except Exception as exc:
        err_msg = f"[DATABASE FATAL] Database connection failed: {exc}"
        logger.error(err_msg)
        print(err_msg)
        if ALLOW_SQLITE_DEV_FALLBACK:
            logger.warning("[DEV ONLY] ALLOW_SQLITE_DEV_FALLBACK is True. Falling back to local development SQLite.")
            DATABASE_URL = _sqlite_default_url()
            engine = _create_engine(DATABASE_URL)
        else:
            raise RuntimeError(
                "FATAL: Unable to connect to configured database. "
                "Silent fallback to SQLite is disabled for production data integrity. "
                f"Error: {exc}"
            )
else:
    if ALLOW_SQLITE_DEV_FALLBACK:
        logger.warning("[DEV ONLY] No DATABASE_URL provided. Using SQLite development database because ALLOW_SQLITE_DEV_FALLBACK is enabled.")
        DATABASE_URL = _sqlite_default_url()
        engine = _create_engine(DATABASE_URL)
    else:
        err_msg = "FATAL: DATABASE_URL environment variable is required. Silent fallback to SQLite is disabled."
        logger.error(err_msg)
        print(err_msg)
        raise RuntimeError(err_msg)

# Factory for request-scoped SQLAlchemy sessions with explicit commit control
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


# Purpose: FastAPI dependency that provides a database session per request and cleans it up.
# Inputs: None.
# Outputs: Yields a SQLAlchemy `Session`; rolls back on error and always closes the session.
def get_db():
    """
    FastAPI dependency that yields a database session for a single request,
    then automatically closes it when the request is finished.
    If an error occurs, it rolls back any uncommitted changes.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
