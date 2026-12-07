"""TapRide API entry point.

Online-only transaction model: every wallet, journey and payment operation is
confirmed by this API before the client reports success. There is no offline
queue or synchronisation endpoint (removed by the updated specification).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from config import get_settings
from database import DatabaseUnavailable, check_connection, database_status, dispose_engine
from deps import AppError
from routers import admin, auth, crew, owner, passenger, public

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("tapride")


async def _maintenance_loop(interval: int) -> None:
    """Flag journeys with no exit after the configured timeout (FR-33)."""
    from database import get_session_factory
    from services import journeys

    while True:
        await asyncio.sleep(interval)
        try:
            session = get_session_factory()()
            try:
                flagged = journeys.flag_stale_journeys(session)
                session.commit()
                if flagged:
                    logger.info("Flagged %s open journeys as missed-exit exceptions", flagged)
            finally:
                session.close()
        except Exception:  # noqa: BLE001 - keep the loop alive; error is logged
            logger.exception("Maintenance task failed")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # Fail fast on missing secrets in production; warn in development.
    settings.jwt_key()
    settings.qr_key()
    settings.pii_key()
    if settings.is_configured:
        try:
            check_connection()
            logger.info("Connected to PostgreSQL at %s", settings.safe_target())
        except DatabaseUnavailable as exc:
            logger.warning("PostgreSQL unavailable at startup: %s", exc)
    else:
        logger.warning("PostgreSQL is not configured; API calls that need the database will fail.")
    if not settings.stripe_configured:
        logger.warning("Stripe is not configured; wallet top-ups will return 503.")
    if not settings.brevo_configured:
        logger.warning("Brevo is not configured; emails will be recorded as not_configured.")

    task = None
    if settings.app_env != "test" and settings.maintenance_interval_seconds > 0:
        task = asyncio.create_task(_maintenance_loop(settings.maintenance_interval_seconds))
    try:
        yield
    finally:
        if task:
            task.cancel()
        dispose_engine()


app = FastAPI(
    title="TapRide API",
    description=(
        "Digital Wallet and Bus Management System API (academic prototype; requires RTSA "
        "validation before production use). Online-only transaction model."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
    return JSONResponse(status_code=422, content={"detail": f"{field}: {first.get('msg', 'invalid value')}"})


@app.exception_handler(OperationalError)
async def db_down_handler(_: Request, exc: OperationalError) -> JSONResponse:
    logger.error("Database operational error: %s", exc.__class__.__name__)
    return JSONResponse(status_code=503, content={"detail": "The service is temporarily unavailable. Try again shortly."})


@app.exception_handler(DatabaseUnavailable)
async def db_unconfigured_handler(_: Request, exc: DatabaseUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "The service is temporarily unavailable. Try again shortly."})


@app.exception_handler(SQLAlchemyError)
async def db_error_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("Unhandled database error")
    return JSONResponse(status_code=500, content={"detail": "Something went wrong. No changes were saved."})


@app.get("/")
def root() -> dict:
    return {"message": "TapRide API is running", "status": "success"}


@app.get("/health")
def health_check() -> dict:
    return {"status": "healthy"}


@app.get("/health/db")
def database_health() -> JSONResponse:
    """Report PostgreSQL connectivity without leaking connection details."""
    status = database_status()
    return JSONResponse(status_code=200 if status["status"] == "connected" else 503, content=status)


for module in (auth, passenger, crew, owner, admin, public):
    app.include_router(module.router)
