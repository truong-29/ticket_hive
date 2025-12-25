"""
Property-based tests for Distributed Lock Service.

Tests correctness properties defined in the design document for distributed locking.
"""

import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from uuid import uuid4

import pytest
from hypothesis import given, strategies as st, settings

from app.services.lock_service import (
    DistributedLock,
    LockService,
    LockAcquisitionError,
    lock_service,
)


# ============================================================================
# Strategies for generating test data
# ============================================================================

# Strategy for valid resource identifiers
resource_id_strategy = st.uuids().map(str)

# Strategy for lock timeout values (1-30 seconds)
lock_timeout_strategy = st.integers(min_value=1, max_value=30)


# ============================================================================
# Property 18: Lock Release After Transaction
# ============================================================================


class TestLockReleaseAfterTransaction:
    """
    **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
    **Validates: Requirements 17.6**

    For any booking transaction (success or failure), the distributed lock
    on event_id SHALL be released.
    """

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_lock_released_after_successful_context_manager(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any successful transaction using context manager, the lock
        SHALL be released after exiting the context.
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)  # Lock acquired
        mock_redis.eval = AsyncMock(return_value=1)  # Lock released

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            service = LockService()

            # Use context manager
            async with service.lock(resource_id) as lock:
                # Verify lock was acquired
                assert lock.is_acquired
                lock_value = lock.lock_value

            # After context exit, verify release was called
            # The eval call is for the Lua script to release the lock
            mock_redis.eval.assert_called()

            # Verify the release script was called with correct key
            call_args = mock_redis.eval.call_args
            assert f"lock:{resource_id}" in call_args[0]

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_lock_released_after_exception_in_context(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any transaction that raises an exception, the lock SHALL still
        be released after the exception.
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)  # Lock acquired
        mock_redis.eval = AsyncMock(return_value=1)  # Lock released

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            service = LockService()

            # Use context manager with exception
            with pytest.raises(ValueError):
                async with service.lock(resource_id) as lock:
                    # Verify lock was acquired
                    assert lock.is_acquired
                    # Simulate transaction failure
                    raise ValueError("Transaction failed")

            # After exception, verify release was still called
            mock_redis.eval.assert_called()

            # Verify the release script was called with correct key
            call_args = mock_redis.eval.call_args
            assert f"lock:{resource_id}" in call_args[0]

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_lock_released_after_manual_acquire_and_release(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any manually acquired lock, calling release() SHALL release
        the lock.
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)  # Lock acquired
        mock_redis.eval = AsyncMock(return_value=1)  # Lock released

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            # Create and acquire lock
            lock = DistributedLock(resource=resource_id)
            acquired = await lock.acquire()

            assert acquired
            assert lock.is_acquired

            # Release lock
            released = await lock.release()

            assert released
            assert not lock.is_acquired

            # Verify release was called
            mock_redis.eval.assert_called()

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100, deadline=None)
    @pytest.mark.asyncio
    async def test_lock_not_acquired_when_redis_unavailable(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        When Redis is unavailable, lock acquisition SHALL fail gracefully.
        """

        # Mock Redis as unavailable - returns None immediately
        async def mock_get_redis():
            return None

        with patch("app.services.lock_service.get_redis", side_effect=mock_get_redis):
            lock = DistributedLock(resource=resource_id)
            acquired = await lock.acquire()

            assert not acquired
            assert not lock.is_acquired

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100, deadline=None)
    @pytest.mark.asyncio
    async def test_lock_service_raises_error_when_cannot_acquire(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        When lock cannot be acquired within timeout, LockAcquisitionError
        SHALL be raised.
        """
        service = LockService()

        # Mock DistributedLock.acquire to always return False
        with patch.object(DistributedLock, "acquire", new_callable=AsyncMock) as mock_acquire:
            mock_acquire.return_value = False

            with pytest.raises(LockAcquisitionError):
                await service.acquire_lock(resource_id)

    @given(
        resource_id=resource_id_strategy,
        lock_timeout=lock_timeout_strategy,
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_lock_uses_correct_timeout(
        self,
        resource_id: str,
        lock_timeout: int,
    ):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any lock with specified timeout, the lock SHALL be created
        with that timeout value.
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)
        mock_redis.eval = AsyncMock(return_value=1)

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            lock = DistributedLock(resource=resource_id, lock_timeout=lock_timeout)
            await lock.acquire()

            # Verify set was called with correct expiration
            mock_redis.set.assert_called_once()
            call_kwargs = mock_redis.set.call_args[1]
            assert call_kwargs["ex"] == lock_timeout

            # Cleanup
            await lock.release()

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_lock_value_is_unique_per_acquisition(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any lock acquisition, the lock value SHALL be unique to
        prevent releasing other processes' locks.
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)
        mock_redis.eval = AsyncMock(return_value=1)

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            # Acquire lock twice
            lock1 = DistributedLock(resource=resource_id)
            await lock1.acquire()
            value1 = lock1.lock_value
            await lock1.release()

            lock2 = DistributedLock(resource=resource_id)
            await lock2.acquire()
            value2 = lock2.lock_value
            await lock2.release()

            # Values should be different
            assert value1 != value2

            # Both should be valid UUIDs
            assert len(value1) == 36  # UUID format
            assert len(value2) == 36

    @given(resource_id=resource_id_strategy)
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_release_only_releases_own_lock(self, resource_id: str):
        """
        **Feature: infrastructure-setup, Property 18: Lock Release After Transaction**
        **Validates: Requirements 17.6**

        For any lock release, the Lua script SHALL only release if the
        lock value matches (preventing releasing others' locks).
        """
        # Create mock Redis client
        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock(return_value=True)
        # Simulate lock value mismatch (return 0 = not released)
        mock_redis.eval = AsyncMock(return_value=0)

        with patch("app.services.lock_service.get_redis", return_value=mock_redis):
            lock = DistributedLock(resource=resource_id)
            await lock.acquire()

            # Release should return False when lock value doesn't match
            released = await lock.release()

            # The release returned False because eval returned 0
            assert not released
