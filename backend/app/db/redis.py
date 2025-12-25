"""
TicketHive - Redis Connection Management

Provides Redis client for caching and distributed locking.
Implements graceful degradation when Redis is unavailable.
"""

import logging
import ssl
from typing import Optional

import redis.asyncio as redis
from redis.exceptions import ConnectionError, TimeoutError, RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)

# Redis client instance
_redis_client: Optional[redis.Redis] = None

# Flag to track Redis availability
_redis_available: bool = True


class RedisConnectionManager:
    """
    Manages Redis connection with graceful degradation.

    When Redis is unavailable, operations fail gracefully
    and the system continues operating in degraded mode.
    """

    def __init__(self):
        self._client: Optional[redis.Redis] = None
        self._is_available: bool = True

    async def get_client(self) -> Optional[redis.Redis]:
        """
        Get Redis client instance.

        Returns:
            Redis client if available, None if Redis is unavailable.
        """
        if self._client is None:
            try:
                # Build connection kwargs
                connection_kwargs = {
                    "encoding": "utf-8",
                    "decode_responses": True,
                    "socket_connect_timeout": 10,
                    "socket_timeout": 10,
                    "retry_on_timeout": True,
                }

                # Get Redis URL and check if SSL is needed
                redis_url = settings.redis_url
                use_ssl = redis_url.startswith("rediss://") or settings.REDIS_SSL
                
                # If SSL is needed but URL uses redis://, convert to rediss://
                if use_ssl and redis_url.startswith("redis://"):
                    redis_url = "rediss://" + redis_url[8:]
                
                # For SSL connections with Redis Cloud, disable cert verification
                if use_ssl:
                    connection_kwargs["ssl_cert_reqs"] = "none"

                self._client = redis.from_url(
                    redis_url,
                    **connection_kwargs,
                )
                # Test connection
                await self._client.ping()
                self._is_available = True
                logger.info("Redis connection established successfully.")
            except (ConnectionError, TimeoutError, RedisError) as e:
                logger.warning(f"Redis connection failed, operating in degraded mode: {e}")
                self._is_available = False
                self._client = None

        return self._client

    @property
    def is_available(self) -> bool:
        """Check if Redis is currently available."""
        return self._is_available

    async def close(self) -> None:
        """Close Redis connection."""
        if self._client is not None:
            try:
                await self._client.close()
            except Exception as e:
                logger.warning(f"Error closing Redis connection: {e}")
            finally:
                self._client = None
                self._is_available = False
                logger.info("Redis connection closed.")

    async def check_connection(self) -> bool:
        """
        Check if Redis connection is healthy.

        Returns:
            True if connection is successful, False otherwise.
        """
        try:
            client = await self.get_client()
            if client is None:
                return False

            await client.ping()
            self._is_available = True
            return True
        except (ConnectionError, TimeoutError, RedisError) as e:
            logger.warning(f"Redis health check failed: {e}")
            self._is_available = False
            return False
        except Exception as e:
            logger.error(f"Unexpected error during Redis health check: {e}")
            self._is_available = False
            return False


# Global Redis connection manager instance
redis_manager = RedisConnectionManager()


async def get_redis() -> Optional[redis.Redis]:
    """
    Get Redis client instance.

    This is the main function to obtain a Redis client.
    Returns None if Redis is unavailable (graceful degradation).

    Returns:
        Redis client instance or None if unavailable.
    """
    return await redis_manager.get_client()


async def close_redis() -> None:
    """
    Close Redis connection.

    Should be called during application shutdown.
    """
    await redis_manager.close()


async def check_redis_connection() -> bool:
    """
    Check if Redis connection is healthy.

    Returns:
        True if connection is successful, False otherwise.
    """
    return await redis_manager.check_connection()


def is_redis_available() -> bool:
    """
    Check if Redis is currently available.

    This is a synchronous check based on the last known state.

    Returns:
        True if Redis was available on last check, False otherwise.
    """
    return redis_manager.is_available


# Utility functions for cache operations with graceful degradation


async def cache_get(key: str) -> Optional[str]:
    """
    Get value from cache with graceful degradation.

    Args:
        key: Cache key.

    Returns:
        Cached value or None if not found or Redis unavailable.
    """
    try:
        client = await get_redis()
        if client is None:
            return None
        return await client.get(key)
    except (ConnectionError, TimeoutError, RedisError) as e:
        logger.warning(f"Cache get failed for key '{key}': {e}")
        return None


async def cache_set(key: str, value: str, ttl: Optional[int] = None) -> bool:
    """
    Set value in cache with graceful degradation.

    Args:
        key: Cache key.
        value: Value to cache.
        ttl: Time-to-live in seconds (uses default if not specified).

    Returns:
        True if successful, False if failed or Redis unavailable.
    """
    try:
        client = await get_redis()
        if client is None:
            return False

        if ttl is None:
            ttl = settings.CACHE_TTL

        await client.set(key, value, ex=ttl)
        return True
    except (ConnectionError, TimeoutError, RedisError) as e:
        logger.warning(f"Cache set failed for key '{key}': {e}")
        return False


async def cache_delete(key: str) -> bool:
    """
    Delete value from cache with graceful degradation.

    Args:
        key: Cache key to delete.

    Returns:
        True if successful, False if failed or Redis unavailable.
    """
    try:
        client = await get_redis()
        if client is None:
            return False

        await client.delete(key)
        return True
    except (ConnectionError, TimeoutError, RedisError) as e:
        logger.warning(f"Cache delete failed for key '{key}': {e}")
        return False


async def cache_invalidate_pattern(pattern: str) -> bool:
    """
    Invalidate all cache keys matching a pattern.

    Args:
        pattern: Pattern to match (e.g., "events:*").

    Returns:
        True if successful, False if failed or Redis unavailable.
    """
    try:
        client = await get_redis()
        if client is None:
            return False

        keys = []
        async for key in client.scan_iter(match=pattern):
            keys.append(key)

        if keys:
            await client.delete(*keys)
            logger.debug(f"Invalidated {len(keys)} cache keys matching '{pattern}'")

        return True
    except (ConnectionError, TimeoutError, RedisError) as e:
        logger.warning(f"Cache invalidation failed for pattern '{pattern}': {e}")
        return False
