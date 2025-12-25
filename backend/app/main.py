"""
TicketHive - FastAPI Application Entry Point

Main application module that initializes FastAPI app with middleware,
routers, and exception handlers.
"""

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from slowapi import _rate_limit_exceeded_handler  # noqa: F401
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.rate_limit import limiter


class ServiceStatus(BaseModel):
    """Status of a single service."""

    status: str
    message: Optional[str] = None


class HealthResponse(BaseModel):
    """Health check response model."""

    status: str
    timestamp: str
    services: dict[str, ServiceStatus]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.

    Handles startup and shutdown events for the application.
    Initializes database and Redis connections on startup,
    and properly closes them on shutdown.
    """
    # Startup
    print(f"Starting {settings.APP_NAME}...")

    # Initialize database connection
    try:
        from app.db.session import init_db

        init_db()
        print("Database connection initialized.")
    except Exception as e:
        print(f"Warning: Database initialization failed: {e}")

    # Initialize Redis connection (graceful degradation if unavailable)
    try:
        from app.db.redis import get_redis

        await get_redis()
        print("Redis connection initialized.")
    except Exception as e:
        print(f"Warning: Redis initialization failed (degraded mode): {e}")

    yield

    # Shutdown
    print(f"Shutting down {settings.APP_NAME}...")

    # Close Redis connection
    try:
        from app.db.redis import close_redis

        await close_redis()
        print("Redis connection closed.")
    except Exception as e:
        print(f"Warning: Error closing Redis connection: {e}")

    # Close database connection
    try:
        from app.db.session import close_db

        close_db()
        print("Database connection closed.")
    except Exception as e:
        print(f"Warning: Error closing database connection: {e}")


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """
    Custom handler for rate limit exceeded errors.

    Returns HTTP 429 with rate limit error details.

    Requirements: 13.2, 13.3, 10.3
    """
    return JSONResponse(
        status_code=429,
        content={
            "error": "RATE_LIMITED",
            "message": f"Rate limit exceeded: {exc.detail}",
            "timestamp": datetime.utcnow().isoformat() + "Z",
        },
        headers={
            "Retry-After": str(60),  # Suggest retry after 60 seconds
        },
    )


def create_application() -> FastAPI:
    """
    Create and configure FastAPI application.

    Returns:
        Configured FastAPI application instance.
    """
    app = FastAPI(
        title=settings.APP_NAME,
        description="High-performance event ticketing system",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Configure rate limiting (Requirements: 13.2, 13.3, 10.3)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

    # Configure CORS middleware (Requirements: 13.1)
    # Only allow requests from whitelisted origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
        expose_headers=["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"],
    )

    # Configure Prometheus metrics
    if settings.PROMETHEUS_ENABLED:
        setup_prometheus_metrics(app)

    # Register API routers
    register_routers(app)

    return app


def register_routers(app: FastAPI) -> None:
    """
    Register all API routers.

    Args:
        app: FastAPI application instance
    """
    from app.api.v1.endpoints.auth import router as auth_router
    from app.api.v1.endpoints.events import router as events_router
    from app.api.v1.endpoints.orders import router as orders_router

    # Register v1 API routers with prefix
    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(events_router, prefix=settings.API_V1_PREFIX)
    app.include_router(orders_router, prefix=settings.API_V1_PREFIX)


def setup_prometheus_metrics(app: FastAPI) -> None:
    """
    Configure Prometheus metrics instrumentation.

    Sets up:
    - Request duration histogram (request_duration_seconds)
    - Request count by method, endpoint, status
    - Custom booking and lock metrics
    - Exposes /metrics endpoint

    Requirements: 8.1, 8.3, 23.1, 23.2, 23.3
    """
    from prometheus_fastapi_instrumentator import Instrumentator

    # Initialize custom metrics (this registers them with the default registry)
    try:
        from app.core.metrics import set_app_info

        set_app_info(version="1.0.0", environment="development" if settings.DEBUG else "production")
    except ImportError:
        pass

    # Create instrumentator with custom settings
    instrumentator = Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_respect_env_var=True,
        should_instrument_requests_inprogress=True,
        excluded_handlers=["/health", "/docs", "/redoc", "/openapi.json"],
        env_var_name="PROMETHEUS_ENABLED",
        inprogress_name="http_requests_inprogress",
        inprogress_labels=True,
    )

    # Add default metrics
    instrumentator.add(default_metrics()).add(request_duration_metrics())

    # Instrument the app and expose /metrics endpoint
    instrumentator.instrument(app).expose(app, endpoint="/metrics", tags=["Monitoring"])


def default_metrics() -> callable:
    """
    Create default metrics instrumentation.

    Returns:
        Instrumentation function for default metrics.
    """
    from prometheus_fastapi_instrumentator.metrics import Info
    from prometheus_client import Counter

    request_count = Counter(
        "http_requests_total",
        "Total HTTP requests",
        ["method", "endpoint", "status"],
    )

    def instrumentation(info: Info) -> None:
        if info.modified_handler:
            request_count.labels(
                method=info.request.method,
                endpoint=info.modified_handler,
                status=info.response.status_code if info.response else 0,
            ).inc()

    return instrumentation


def request_duration_metrics() -> callable:
    """
    Create request duration metrics instrumentation.

    Returns:
        Instrumentation function for request duration.
    """
    from prometheus_fastapi_instrumentator.metrics import Info
    from prometheus_client import Histogram

    request_duration = Histogram(
        "request_duration_seconds",
        "Request duration in seconds",
        ["method", "endpoint", "status"],
        buckets=(0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0),
    )

    def instrumentation(info: Info) -> None:
        if info.modified_handler and info.modified_duration:
            request_duration.labels(
                method=info.request.method,
                endpoint=info.modified_handler,
                status=info.response.status_code if info.response else 0,
            ).observe(info.modified_duration)

    return instrumentation


# Create application instance
app = create_application()


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Global exception handler for unhandled exceptions.

    Returns a standardized error response.
    """
    return JSONResponse(
        status_code=500,
        content={
            "error": "INTERNAL_ERROR",
            "message": "An unexpected error occurred",
            "timestamp": datetime.utcnow().isoformat() + "Z",
        },
    )


async def check_database_health() -> ServiceStatus:
    """
    Check database connectivity.

    Returns:
        ServiceStatus with database health information.
    """
    try:
        from app.db.session import check_db_connection

        is_connected = await check_db_connection()
        if is_connected:
            return ServiceStatus(status="healthy", message="Connected to CockroachDB")
        return ServiceStatus(status="unhealthy", message="Database connection failed")
    except ImportError:
        return ServiceStatus(status="not_configured", message="Database module not initialized")
    except Exception as e:
        return ServiceStatus(status="unhealthy", message=str(e))


async def check_redis_health() -> ServiceStatus:
    """
    Check Redis connectivity.

    Returns:
        ServiceStatus with Redis health information.
    """
    try:
        from app.db.redis import check_redis_connection

        is_connected = await check_redis_connection()
        if is_connected:
            return ServiceStatus(status="healthy", message="Connected to Redis")
        return ServiceStatus(status="unhealthy", message="Redis connection failed")
    except ImportError:
        return ServiceStatus(status="not_configured", message="Redis module not initialized")
    except Exception as e:
        return ServiceStatus(status="degraded", message=f"Redis unavailable: {str(e)}")


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns the status of all service connections including:
    - Database (CockroachDB)
    - Redis

    Requirements: 3.2, 4.4, 5.3
    """
    db_status = await check_database_health()
    redis_status = await check_redis_health()

    services = {
        "database": db_status,
        "redis": redis_status,
    }

    # Determine overall status
    statuses = [s.status for s in services.values()]
    if all(s == "healthy" for s in statuses):
        overall_status = "healthy"
    elif any(s == "unhealthy" for s in statuses):
        overall_status = "unhealthy"
    elif any(s == "degraded" for s in statuses):
        overall_status = "degraded"
    else:
        overall_status = "initializing"

    return HealthResponse(
        status=overall_status,
        timestamp=datetime.utcnow().isoformat() + "Z",
        services=services,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
    )
