"""
TicketHive - API Dependencies

Provides FastAPI dependency injection for database sessions,
Redis connections, and authentication.

Requirements: 12.1, 12.2, 12.3, 12.4
"""

import logging
from typing import Annotated, Generator, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session
import redis.asyncio as redis

from app.db.session import get_db as get_db_session
from app.db.redis import get_redis as get_redis_client, is_redis_available
from app.core.security import decode_token
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

# OAuth2 scheme for token extraction from Authorization header
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency to get database session.

    Creates a new SQLAlchemy session for each request and ensures
    proper cleanup after the request is complete.

    Yields:
        SQLAlchemy Session instance.

    Example:
        @app.get("/items")
        def get_items(db: Session = Depends(get_db)):
            return db.query(Item).all()
    """
    yield from get_db_session()


async def get_redis() -> Optional[redis.Redis]:
    """
    FastAPI dependency to get Redis connection.

    Returns None if Redis is unavailable, allowing the application
    to continue operating in degraded mode without caching.

    Returns:
        Redis client instance or None if unavailable.

    Example:
        @app.get("/cached-data")
        async def get_cached_data(redis: Optional[redis.Redis] = Depends(get_redis)):
            if redis:
                cached = await redis.get("key")
                if cached:
                    return cached
            # Fallback to database query
            ...
    """
    return await get_redis_client()


async def get_redis_required() -> redis.Redis:
    """
    FastAPI dependency to get Redis connection (required).

    Raises HTTPException if Redis is unavailable.
    Use this for endpoints that absolutely require Redis.

    Returns:
        Redis client instance.

    Raises:
        HTTPException: If Redis is unavailable.

    Example:
        @app.post("/lock-resource")
        async def lock_resource(redis: redis.Redis = Depends(get_redis_required)):
            # Redis is guaranteed to be available here
            await redis.set("lock:resource", "1", ex=10)
    """
    client = await get_redis_client()

    if client is None:
        logger.error("Redis is required but unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Service temporarily unavailable, please retry"
        )

    return client


def check_redis_status() -> dict:
    """
    Get Redis connection status for health checks.

    Returns:
        Dictionary with Redis status information.
    """
    return {"available": is_redis_available(), "mode": "normal" if is_redis_available() else "degraded"}


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """
    FastAPI dependency to get current authenticated user.

    Extracts and validates JWT token from Authorization header,
    then retrieves the corresponding user from database.

    Args:
        token: JWT access token from Authorization header
        db: Database session

    Returns:
        Authenticated User object

    Raises:
        HTTPException 401: If token is invalid, expired, or user not found

    Requirements: 12.1, 12.2

    Example:
        @app.get("/protected")
        async def protected_endpoint(user: User = Depends(get_current_user)):
            return {"user_id": user.id}
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        # Decode and validate token
        payload = decode_token(token)

        # Verify token type is access token
        token_type = payload.get("token_type")
        if token_type != "access":
            logger.warning("Attempted to use non-access token for authentication")
            raise credentials_exception

        # Extract user_id from payload
        user_id: str = payload.get("user_id")
        if user_id is None:
            logger.warning("Token missing user_id claim")
            raise credentials_exception

    except JWTError as e:
        logger.warning(f"JWT validation failed: {e}")
        raise credentials_exception

    # Retrieve user from database
    user = db.query(User).filter(User.id == user_id).first()

    if user is None:
        logger.warning(f"User not found for token user_id: {user_id}")
        raise credentials_exception

    if not user.is_active:
        logger.warning(f"Inactive user attempted access: {user_id}")
        raise credentials_exception

    return user


async def get_current_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """
    FastAPI dependency to verify admin role.

    Requires a valid authenticated user with admin role.

    Args:
        current_user: Authenticated user from get_current_user dependency

    Returns:
        Admin User object

    Raises:
        HTTPException 403: If user is not an admin

    Requirements: 12.3, 12.4

    Example:
        @app.post("/admin/events")
        async def create_event(admin: User = Depends(get_current_admin)):
            # Only admins can reach here
            ...
    """
    if current_user.role != UserRole.ADMIN:
        logger.warning(f"Non-admin user attempted admin access: {current_user.id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    return current_user
