"""
Unit tests for event module.

Tests CRUD operations and caching functionality.
Requirements: 25.2
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from app.services.event_service import (
    EventService,
    EventNotFoundError,
    EventVersionConflictError,
    EventDeletionError,
)
from app.schemas.event_schema import EventCreate, EventUpdate
from app.models.event import Event
from app.models.ticket import Ticket, TicketStatus


class TestEventServiceCreate:
    """Tests for event creation."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        db = MagicMock()
        db.add = MagicMock()
        db.add_all = MagicMock()
        db.commit = MagicMock()
        db.refresh = MagicMock()
        return db

    @pytest.fixture
    def event_service(self, mock_db):
        """Create EventService instance with mock db."""
        return EventService(mock_db)

    @pytest.mark.asyncio
    async def test_create_event_success(self, event_service, mock_db):
        """Event creation should create event and tickets."""
        event_data = EventCreate(
            title="Test Concert",
            description="A test concert",
            total_tickets=100,
            price=Decimal("50.00"),
            start_time=datetime.utcnow() + timedelta(days=30),
        )

        # Mock refresh to set created_at
        def mock_refresh(obj):
            if hasattr(obj, "created_at") and obj.created_at is None:
                obj.created_at = datetime.utcnow()

        mock_db.refresh.side_effect = mock_refresh

        with patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock):
            result = await event_service.create_event(event_data)

        # Verify event was added
        mock_db.add.assert_called()
        # Verify tickets were added (add_all called with list of tickets)
        mock_db.add_all.assert_called_once()
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_event_generates_correct_ticket_count(self, event_service, mock_db):
        """Event creation should generate exact number of tickets."""
        total_tickets = 50
        event_data = EventCreate(
            title="Test Event",
            total_tickets=total_tickets,
            price=Decimal("25.00"),
            start_time=datetime.utcnow() + timedelta(days=7),
        )

        # Mock refresh to set created_at
        def mock_refresh(obj):
            if hasattr(obj, "created_at") and obj.created_at is None:
                obj.created_at = datetime.utcnow()

        mock_db.refresh.side_effect = mock_refresh

        with patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock):
            await event_service.create_event(event_data)

        # Get the tickets that were added
        add_all_call = mock_db.add_all.call_args
        tickets = add_all_call[0][0]

        assert len(tickets) == total_tickets


class TestEventServiceRead:
    """Tests for event reading operations."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def event_service(self, mock_db):
        """Create EventService instance with mock db."""
        return EventService(mock_db)

    @pytest.mark.asyncio
    async def test_get_event_from_cache(self, event_service, mock_db):
        """Get event should return cached data if available."""
        event_id = str(uuid4())
        cached_data = (
            '{"id": "'
            + event_id
            + '", "title": "Cached Event", "description": null, "total_tickets": 100, "available_tickets": 50, "price": "25.00", "start_time": "2025-01-01T00:00:00", "version": 1, "created_at": "2025-01-01T00:00:00", "updated_at": null}'
        )

        with patch("app.services.event_service.cache_get", new_callable=AsyncMock) as mock_cache:
            mock_cache.return_value = cached_data

            result = await event_service.get_event(event_id)

        assert result.title == "Cached Event"
        # Database should not be queried
        mock_db.get.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_event_cache_miss(self, event_service, mock_db):
        """Get event should query database on cache miss."""
        event_id = str(uuid4())

        # Mock event from database
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.title = "DB Event"
        mock_event.description = None
        mock_event.total_tickets = 100
        mock_event.available_tickets = 100
        mock_event.price = Decimal("30.00")
        mock_event.start_time = datetime.utcnow()
        mock_event.version = 1
        mock_event.created_at = datetime.utcnow()
        mock_event.updated_at = None

        mock_db.get.return_value = mock_event

        with (
            patch("app.services.event_service.cache_get", new_callable=AsyncMock) as mock_cache_get,
            patch("app.services.event_service.cache_set", new_callable=AsyncMock),
        ):
            mock_cache_get.return_value = None  # Cache miss

            result = await event_service.get_event(event_id)

        assert result.title == "DB Event"
        mock_db.get.assert_called_once_with(Event, event_id)

    @pytest.mark.asyncio
    async def test_get_event_not_found(self, event_service, mock_db):
        """Get event should raise error if not found."""
        event_id = str(uuid4())
        mock_db.get.return_value = None

        with patch("app.services.event_service.cache_get", new_callable=AsyncMock) as mock_cache:
            mock_cache.return_value = None

            with pytest.raises(EventNotFoundError):
                await event_service.get_event(event_id)


class TestEventServiceUpdate:
    """Tests for event update operations."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def event_service(self, mock_db):
        """Create EventService instance with mock db."""
        return EventService(mock_db)

    @pytest.mark.asyncio
    async def test_update_event_success(self, event_service, mock_db):
        """Event update should increment version."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.title = "Original Title"
        mock_event.description = None
        mock_event.total_tickets = 100
        mock_event.available_tickets = 100
        mock_event.price = Decimal("30.00")
        mock_event.start_time = datetime.utcnow()
        mock_event.version = 1
        mock_event.created_at = datetime.utcnow()
        mock_event.updated_at = None

        mock_db.get.return_value = mock_event

        update_data = EventUpdate(title="Updated Title", version=1)

        with (
            patch("app.services.event_service.cache_delete", new_callable=AsyncMock),
            patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock),
        ):
            result = await event_service.update_event(event_id, update_data)

        # Version should be incremented
        assert mock_event.version == 2
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_event_version_conflict(self, event_service, mock_db):
        """Event update should fail on version mismatch."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_event.version = 2  # Current version is 2

        mock_db.get.return_value = mock_event

        # Try to update with old version
        update_data = EventUpdate(title="Updated Title", version=1)

        with pytest.raises(EventVersionConflictError):
            await event_service.update_event(event_id, update_data)

    @pytest.mark.asyncio
    async def test_update_event_not_found(self, event_service, mock_db):
        """Event update should fail if event not found."""
        event_id = str(uuid4())
        mock_db.get.return_value = None

        update_data = EventUpdate(title="Updated Title", version=1)

        with pytest.raises(EventNotFoundError):
            await event_service.update_event(event_id, update_data)


class TestEventServiceDelete:
    """Tests for event deletion operations."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def event_service(self, mock_db):
        """Create EventService instance with mock db."""
        return EventService(mock_db)

    @pytest.mark.asyncio
    async def test_delete_event_success(self, event_service, mock_db):
        """Event deletion should succeed if no sold tickets."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_db.get.return_value = mock_event

        # No sold tickets
        mock_db.execute.return_value.scalar.return_value = 0

        with (
            patch("app.services.event_service.cache_delete", new_callable=AsyncMock),
            patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock),
        ):
            await event_service.delete_event(event_id)

        mock_db.delete.assert_called_once_with(mock_event)
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_event_with_sold_tickets(self, event_service, mock_db):
        """Event deletion should fail if tickets are sold."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_db.get.return_value = mock_event

        # Has sold tickets
        mock_db.execute.return_value.scalar.return_value = 5

        with pytest.raises(EventDeletionError):
            await event_service.delete_event(event_id)

    @pytest.mark.asyncio
    async def test_delete_event_not_found(self, event_service, mock_db):
        """Event deletion should fail if event not found."""
        event_id = str(uuid4())
        mock_db.get.return_value = None

        with pytest.raises(EventNotFoundError):
            await event_service.delete_event(event_id)


class TestEventServiceCaching:
    """Tests for caching behavior."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def event_service(self, mock_db):
        """Create EventService instance with mock db."""
        return EventService(mock_db)

    @pytest.mark.asyncio
    async def test_cache_invalidation_on_update(self, event_service, mock_db):
        """Cache should be invalidated when event is updated."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.title = "Original"
        mock_event.description = None
        mock_event.total_tickets = 100
        mock_event.available_tickets = 100
        mock_event.price = Decimal("30.00")
        mock_event.start_time = datetime.utcnow()
        mock_event.version = 1
        mock_event.created_at = datetime.utcnow()
        mock_event.updated_at = None

        mock_db.get.return_value = mock_event

        update_data = EventUpdate(title="Updated", version=1)

        with (
            patch("app.services.event_service.cache_delete", new_callable=AsyncMock) as mock_delete,
            patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock) as mock_invalidate,
        ):
            await event_service.update_event(event_id, update_data)

        # Cache should be invalidated
        mock_delete.assert_called_once()
        mock_invalidate.assert_called_once()

    @pytest.mark.asyncio
    async def test_cache_invalidation_on_delete(self, event_service, mock_db):
        """Cache should be invalidated when event is deleted."""
        event_id = str(uuid4())

        mock_event = MagicMock(spec=Event)
        mock_db.get.return_value = mock_event
        mock_db.execute.return_value.scalar.return_value = 0

        with (
            patch("app.services.event_service.cache_delete", new_callable=AsyncMock) as mock_delete,
            patch("app.services.event_service.cache_invalidate_pattern", new_callable=AsyncMock) as mock_invalidate,
        ):
            await event_service.delete_event(event_id)

        mock_delete.assert_called_once()
        mock_invalidate.assert_called_once()
