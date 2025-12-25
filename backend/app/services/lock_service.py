"""
TicketHive - Distributed Lock Service

Implements Redlock algorithm for distributed locking using Redis.
Used to prevent race conditions during ticket booking.

Requirements:
- 17.1: Acquire distributed lock on event_id using Redis Redlock
- 17.2: Lock timeout 10 seconds
- 17.6: Lock release after transaction
- 23.1, 23.2: Record lock acquisition metrics
"""

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from redis.asyncio import Redis
from redis.exceptions import ConnectionError, TimeoutError, RedisError

from app.core.config import settings
from app.db.redis import get_redis

logger = logging.getLogger(__name__)


# Import metrics (lazy to avoid circular imports)
def _get_metrics():
    """Lazy import of metrics module."""
    try:
        from app.core.metrics import (
            record_lock_acquisition,
            record_lock_held,
        )

        return record_lock_acquisition, record_lock_held
    except ImportError:
        return None, None


class LockAcquisitionError(Exception):
    """Raised when lock cannot be acquired within timeout."""

    pass


class DistributedLock:
    """
    Distributed lock implementation using Redis.

    Implements a simplified Redlock algorithm for single Redis instance.
    For production with multiple Redis instances, consider using
    the full Redlock algorithm with multiple nodes.

    Attributes:
        resource: The resource identifier to lock (e.g., event_id)
        lock_timeout: How long the lock is held before auto-release (seconds)
        acquire_timeout: How long to wait when trying to acquire lock (seconds)
    """

    # Lua script for atomic lock release
    # Only releases if the lock value matches (prevents releasing others' locks)
    RELEASE_SCRIPT = """
    if redis.call("get", KEYS[1]) == ARGV[1] then
        return redis.call("del", KEYS[1])
    else
        return 0
    end
    """

    # Lua script for atomic lock extension
    EXTEND_SCRIPT = """
    if redis.call("get", KEYS[1]) == ARGV[1] then
        return redis.call("pexpire", KEYS[1], ARGV[2])
    else
        return 0
    end
    """

    def __init__(
        self,
        resource: str,
        lock_timeout: int = None,
        acquire_timeout: int = None,
    ):
        """
        Initialize distributed lock.

        Args:
            resource: Resource identifier to lock
            lock_timeout: Lock auto-release timeout in seconds (default from config)
            acquire_timeout: Max time to wait for lock acquisition in seconds
        """
        self.resource = resource
        self.lock_timeout = lock_timeout or settings.REDIS_LOCK_TIMEOUT
        self.acquire_timeout = acquire_timeout or settings.REDIS_LOCK_TIMEOUT
        self.lock_key = f"lock:{resource}"
        self.lock_value: Optional[str] = None
        self._redis: Optional[Redis] = None
        self._acquired = False

    async def _get_redis(self) -> Optional[Redis]:
        """Get Redis client."""
        if self._redis is None:
            self._redis = await get_redis()
        return self._redis

    async def acquire(self) -> bool:
        """
        Attempt to acquire the distributed lock.

        Uses SET NX (set if not exists) with expiration for atomic lock acquisition.
        Retries with exponential backoff until acquire_timeout is reached.

        Returns:
            True if lock acquired, False otherwise.
        """
        redis_client = await self._get_redis()
        if redis_client is None:
            logger.warning(f"Redis unavailable, cannot acquire lock for {self.resource}")
            # Record metrics for failed acquisition
            record_lock_acquisition, record_lock_held = _get_metrics()
            if record_lock_acquisition:
                record_lock_acquisition("event", False, 0)
            return False

        # Generate unique lock value for this lock holder
        self.lock_value = str(uuid.uuid4())

        start_time = time.time()
        retry_delay = 0.01  # Start with 10ms
        max_retry_delay = 0.5  # Max 500ms between retries

        while (time.time() - start_time) < self.acquire_timeout:
            try:
                # Attempt to acquire lock with SET NX EX
                acquired = await redis_client.set(
                    self.lock_key,
                    self.lock_value,
                    nx=True,  # Only set if not exists
                    ex=self.lock_timeout,  # Expiration in seconds
                )

                if acquired:
                    self._acquired = True
                    duration = time.time() - start_time
                    logger.debug(
                        f"Lock acquired for {self.resource} " f"(value={self.lock_value[:8]}...) in {duration:.3f}s"
                    )
                    # Record successful lock acquisition metrics
                    record_lock_acquisition, record_lock_held = _get_metrics()
                    if record_lock_acquisition:
                        record_lock_acquisition("event", True, duration)
                    if record_lock_held:
                        record_lock_held("event", 1)
                    return True

                # Lock not acquired, wait and retry
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, max_retry_delay)

            except (ConnectionError, TimeoutError, RedisError) as e:
                logger.warning(f"Redis error during lock acquisition: {e}")
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, max_retry_delay)

        # Record failed lock acquisition metrics
        duration = time.time() - start_time
        record_lock_acquisition, record_lock_held = _get_metrics()
        if record_lock_acquisition:
            record_lock_acquisition("event", False, duration)

        logger.warning(f"Failed to acquire lock for {self.resource} " f"within {self.acquire_timeout}s timeout")
        return False

    async def release(self) -> bool:
        """
        Release the distributed lock.

        Uses Lua script for atomic check-and-delete to ensure
        we only release our own lock (not someone else's).

        Returns:
            True if lock released, False if lock was not held or already expired.
        """
        if not self._acquired or self.lock_value is None:
            logger.debug(f"Lock for {self.resource} was not acquired, nothing to release")
            return False

        redis_client = await self._get_redis()
        if redis_client is None:
            logger.warning(f"Redis unavailable, cannot release lock for {self.resource}")
            self._acquired = False
            # Record lock release in metrics
            _, record_lock_held = _get_metrics()
            if record_lock_held:
                record_lock_held("event", -1)
            return False

        try:
            # Use Lua script for atomic release
            result = await redis_client.eval(
                self.RELEASE_SCRIPT,
                1,  # Number of keys
                self.lock_key,
                self.lock_value,
            )

            released = result == 1
            if released:
                logger.debug(f"Lock released for {self.resource} " f"(value={self.lock_value[:8]}...)")
            else:
                logger.warning(
                    f"Lock for {self.resource} was not released "
                    f"(may have expired or been released by another process)"
                )

            # Record lock release in metrics
            _, record_lock_held = _get_metrics()
            if record_lock_held:
                record_lock_held("event", -1)

            self._acquired = False
            self.lock_value = None
            return released

        except (ConnectionError, TimeoutError, RedisError) as e:
            logger.error(f"Redis error during lock release: {e}")
            # Record lock release in metrics even on error
            _, record_lock_held = _get_metrics()
            if record_lock_held:
                record_lock_held("event", -1)
            self._acquired = False
            self.lock_value = None
            return False

    async def extend(self, additional_time: int = None) -> bool:
        """
        Extend the lock timeout.

        Args:
            additional_time: Additional time in seconds (default: lock_timeout)

        Returns:
            True if extended, False if lock not held or extension failed.
        """
        if not self._acquired or self.lock_value is None:
            return False

        redis_client = await self._get_redis()
        if redis_client is None:
            return False

        extend_time = additional_time or self.lock_timeout

        try:
            result = await redis_client.eval(
                self.EXTEND_SCRIPT,
                1,
                self.lock_key,
                self.lock_value,
                extend_time * 1000,  # Convert to milliseconds
            )
            return result == 1
        except (ConnectionError, TimeoutError, RedisError) as e:
            logger.error(f"Redis error during lock extension: {e}")
            return False

    @property
    def is_acquired(self) -> bool:
        """Check if lock is currently held."""
        return self._acquired


class LockService:
    """
    Service for managing distributed locks.

    Provides high-level interface for acquiring and releasing locks
    with proper error handling and context manager support.
    """

    def __init__(self):
        self._locks: dict[str, DistributedLock] = {}

    async def acquire_lock(
        self,
        resource: str,
        lock_timeout: int = None,
        acquire_timeout: int = None,
    ) -> DistributedLock:
        """
        Acquire a distributed lock for a resource.

        Args:
            resource: Resource identifier (e.g., event_id)
            lock_timeout: Lock auto-release timeout in seconds
            acquire_timeout: Max time to wait for lock acquisition

        Returns:
            DistributedLock instance if acquired

        Raises:
            LockAcquisitionError: If lock cannot be acquired within timeout
        """
        lock = DistributedLock(
            resource=resource,
            lock_timeout=lock_timeout,
            acquire_timeout=acquire_timeout,
        )

        acquired = await lock.acquire()
        if not acquired:
            raise LockAcquisitionError(
                f"Failed to acquire lock for resource '{resource}' " f"within {lock.acquire_timeout} seconds"
            )

        return lock

    async def release_lock(self, lock: DistributedLock) -> bool:
        """
        Release a distributed lock.

        Args:
            lock: The lock to release

        Returns:
            True if released successfully
        """
        return await lock.release()

    @asynccontextmanager
    async def lock(
        self,
        resource: str,
        lock_timeout: int = None,
        acquire_timeout: int = None,
    ):
        """
        Context manager for distributed locking.

        Automatically acquires lock on entry and releases on exit,
        ensuring lock is always released even if an exception occurs.

        Args:
            resource: Resource identifier to lock
            lock_timeout: Lock auto-release timeout in seconds
            acquire_timeout: Max time to wait for lock acquisition

        Yields:
            DistributedLock instance

        Raises:
            LockAcquisitionError: If lock cannot be acquired

        Example:
            async with lock_service.lock("event:123") as lock:
                # Critical section - only one process can execute this
                await process_booking()
        """
        lock = await self.acquire_lock(
            resource=resource,
            lock_timeout=lock_timeout,
            acquire_timeout=acquire_timeout,
        )

        try:
            yield lock
        finally:
            # Always release lock, even if exception occurs
            await lock.release()


# Global lock service instance
lock_service = LockService()


# Convenience functions


async def acquire_event_lock(event_id: str) -> DistributedLock:
    """
    Acquire lock for an event (used during ticket booking).

    Args:
        event_id: The event ID to lock

    Returns:
        DistributedLock instance

    Raises:
        LockAcquisitionError: If lock cannot be acquired
    """
    return await lock_service.acquire_lock(
        resource=f"event:{event_id}",
        lock_timeout=settings.REDIS_LOCK_TIMEOUT,
        acquire_timeout=settings.REDIS_LOCK_TIMEOUT,
    )


@asynccontextmanager
async def event_lock(event_id: str):
    """
    Context manager for event locking during booking.

    Args:
        event_id: The event ID to lock

    Yields:
        DistributedLock instance

    Example:
        async with event_lock("event-uuid") as lock:
            # Book tickets safely
            await book_tickets(event_id, ticket_ids)
    """
    async with lock_service.lock(
        resource=f"event:{event_id}",
        lock_timeout=settings.REDIS_LOCK_TIMEOUT,
        acquire_timeout=settings.REDIS_LOCK_TIMEOUT,
    ) as lock:
        yield lock
