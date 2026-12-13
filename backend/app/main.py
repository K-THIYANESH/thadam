import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import (
    auth,
    evidence_reports,
    forensics,
    investigations,
    media,
    simulation_eval,
    system,
    users_teams,
)
from .core.config import get_settings
from .core.database import engine, ensure_schema_columns, get_db, init_fts
from .services.seed import seed_database

settings = get_settings()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("thadam")

_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_AUTH_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_SENSITIVE_AUTH_PATHS = ("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/forgot-password", "/api/v1/auth/reset-password")


def initialize_database() -> None:
    """Ensure tables/columns exist, initialize SQLite FTS5 if applicable, and seed defaults."""
    ensure_schema_columns(engine)
    init_fts(engine)
    with next(get_db()) as db:
        seed_database(db)


def startup() -> None:
    """Callable initialization hook for tests and CLI scripts."""
    initialize_database()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="THADAM API",
    version=settings.api_version,
    description="AI-Powered Media Forensics, Misinformation Intelligence & Digital Evidence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    # Rate limiting (exempt health checks)
    if settings.enable_rate_limit and not request.url.path.endswith("/health"):
        ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "unknown")).split(",")[0].strip()
        now = time.monotonic()
        bucket = _RATE_BUCKETS[ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= settings.rate_limit_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Retry shortly."},
                headers={"Retry-After": "60"},
            )
        bucket.append(now)

        if request.url.path in _SENSITIVE_AUTH_PATHS:
            auth_bucket = _AUTH_RATE_BUCKETS[ip]
            while auth_bucket and now - auth_bucket[0] > 60.0:
                auth_bucket.popleft()
            if len(auth_bucket) >= 20:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Authentication rate limit exceeded. Wait 60 seconds."},
                    headers={"Retry-After": "60"},
                )
            auth_bucket.append(now)

    # CSRF Origin check when a state-changing request relies solely on auth cookies
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not request.headers.get("authorization"):
        if request.cookies.get("thadam_access_token") or request.cookies.get("thadam_refresh_token"):
            origin = request.headers.get("origin")
            if origin and origin not in settings.cors_origin_list:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-site cookie request blocked by CSRF origin policy."},
                )

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled error processing %s %s", request.method, request.url.path)
        response = JSONResponse(status_code=500, content={"detail": "Internal server error"})

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/v1/auth"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.env == "production" or settings.cookie_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:")
    return response


app.include_router(system.router)
app.include_router(auth.router)
app.include_router(users_teams.router)
app.include_router(media.router)
app.include_router(investigations.router)
app.include_router(forensics.router)
app.include_router(evidence_reports.router)
app.include_router(simulation_eval.router)
