"""
TicketHive - Rate Limiting Configuration

Configures rate limiting using slowapi to protect API endpoints.

Requirements: 13.2, 13.3, 10.3
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings


def get_client_ip(request) -> str:
    """
    Get client IP address from request.

    Handles X-Forwarded-For header for requests behind proxy.

    Args:
        request: FastAPI/Starlette request object

    Returns:
        Client IP address string
    """
    # Check for X-Forwarded-For header (when behind proxy like Nginx)
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        # Get the first IP in the chain (original client)
        return forwarded_for.split(",")[0].strip()

    # Check for X-Real-IP header
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip

    # Fall back to direct client address
    return get_remote_address(request)


# Create limiter instance with custom key function
limiter = Limiter(
    key_func=get_client_ip,
    default_limits=[f"{settings.RATE_LIMIT_PER_MINUTE}/minute"],
    storage_uri=settings.REDIS_URL if settings.REDIS_URL else None,
    strategy="fixed-window",
)


# Rate limit decorators for specific endpoints
def general_rate_limit():
    """
    Rate limit decorator for general endpoints.

    Limits to RATE_LIMIT_PER_MINUTE requests per minute per IP.
    Default: 100 requests/minute

    Requirements: 13.2
    """
    return limiter.limit(f"{settings.RATE_LIMIT_PER_MINUTE}/minute")


def login_rate_limit():
    """
    Rate limit decorator for login endpoint.

    Limits to LOGIN_RATE_LIMIT_PER_MINUTE requests per minute per IP.
    Default: 5 requests/minute

    Requirements: 13.3, 10.3
    """
    return limiter.limit(f"{settings.LOGIN_RATE_LIMIT_PER_MINUTE}/minute")
