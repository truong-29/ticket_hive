"""
TicketHive - Database Module

Provides database session management, Redis connection utilities,
and SQLAlchemy base classes.
"""

from app.db.base import Base, TimestampMixin
from app.db.session import (
    get_db,
    get_engine,
    init_db,
    close_db,
    check_db_connection,
)
from app.db.redis import (
    get_redis,
    close_redis,
    check_redis_connection,
    is_redis_available,
    cache_get,
    cache_set,
    cache_delete,
    cache_invalidate_pattern,
    redis_manager,
)

__all__ = [
    # SQLAlchemy Base
    "Base",
    "TimestampMixin",
    # Database session
    "get_db",
    "get_engine",
    "init_db",
    "close_db",
    "check_db_connection",
    # Redis
    "get_redis",
    "close_redis",
    "check_redis_connection",
    "is_redis_available",
    "cache_get",
    "cache_set",
    "cache_delete",
    "cache_invalidate_pattern",
    "redis_manager",
]
