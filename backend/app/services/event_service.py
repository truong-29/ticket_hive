"""
TicketHive - Event Service

Business logic for event management with caching support.
Implements cache-aside pattern for optimal performance.
"""

import json
import logging
from datetime import datetime
from decimal import Decimal
from typing import Any  # noqa: F401
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.redis import cache_get, cache_set, cache_delete, cache_invalidate_pattern
from app.models.event import Event
from app.models.ticket import Ticket, TicketStatus
from app.schemas.event_schema import EventCreate, EventUpdate, EventResponse, EventListResponse

logger = logging.getLogger(__name__)

# Cache key patterns
CACHE_KEY_EVENT = "event:{event_id}"
CACHE_KEY_EVENTS_LIST = "events:list:page:{page}:size:{size}"
CACHE_KEY_EVENTS_PATTERN = "events:*"


class EventServiceError(Exception):
    """Base exception for event service errors."""

    pass


class EventNotFoundError(EventServiceError):
    """Raised when event is not found."""

    pass


class EventVersionConflictError(EventServiceError):
    """Raised when optimistic locking conflict occurs."""

    pass


class EventDeletionError(EventServiceError):
    """Raised when event cannot be deleted."""

    pass


def _serialize_event(event: Event) -> str:
    """Serialize event to JSON string for caching."""
    return json.dumps(
        {
            "id": event.id,
            "title": event.title,
            "description": event.description,
            "total_tickets": event.total_tickets,
            "available_tickets": event.available_tickets,
            "price": str(event.price),
            "start_time": event.start_time.isoformat(),
            "version": event.version,
            "created_at": event.created_at.isoformat() if event.created_at else None,
            "updated_at": event.updated_at.isoformat() if event.updated_at else None,
        }
    )


def _deserialize_event(data: str) -> dict:
    """Deserialize event from JSON string."""
    event_dict = json.loads(data)
    event_dict["price"] = Decimal(event_dict["price"])
    event_dict["start_time"] = datetime.fromisoformat(event_dict["start_time"])
    if event_dict.get("created_at"):
        event_dict["created_at"] = datetime.fromisoformat(event_dict["created_at"])
    if event_dict.get("updated_at"):
        event_dict["updated_at"] = datetime.fromisoformat(event_dict["updated_at"])
    return event_dict


def _serialize_events_list(events: list[Event], total: int, page: int, size: int) -> str:
    """Serialize events list to JSON string for caching."""
    return json.dumps(
        {
            "items": [
                {
                    "id": e.id,
                    "title": e.title,
                    "description": e.description,
                    "total_tickets": e.total_tickets,
                    "available_tickets": e.available_tickets,
                    "price": str(e.price),
                    "start_time": e.start_time.isoformat(),
                    "version": e.version,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                    "updated_at": e.updated_at.isoformat() if e.updated_at else None,
                }
                for e in events
            ],
            "total": total,
            "page": page,
            "size": size,
        }
    )


def _deserialize_events_list(data: str) -> dict:
    """Deserialize events list from JSON string."""
    result = json.loads(data)
    for item in result["items"]:
        item["price"] = Decimal(item["price"])
        item["start_time"] = datetime.fromisoformat(item["start_time"])
        if item.get("created_at"):
            item["created_at"] = datetime.fromisoformat(item["created_at"])
        if item.get("updated_at"):
            item["updated_at"] = datetime.fromisoformat(item["updated_at"])
    return result


class EventService:
    """
    Service for event management operations.

    Implements cache-aside pattern for read operations:
    1. Check cache first
    2. If cache miss, query database
    3. Store result in cache
    4. Return result

    Write operations invalidate relevant cache entries.
    """

    def __init__(self, db: Session):
        """
        Initialize event service.

        Args:
            db: SQLAlchemy database session.
        """
        self.db = db

    async def list_events(
        self,
        page: int = 1,
        size: int = 10,
        upcoming_only: bool = True,
    ) -> EventListResponse:
        """
        List events with pagination and caching.

        Implements cache-aside pattern:
        1. Check Redis cache for cached result
        2. If cache miss, query database
        3. Cache the result with TTL
        4. Return paginated result

        Args:
            page: Page number (1-indexed).
            size: Number of items per page.
            upcoming_only: If True, only return upcoming events.

        Returns:
            EventListResponse with paginated events.
        """
        cache_key = CACHE_KEY_EVENTS_LIST.format(page=page, size=size)

        # Try to get from cache
        cached_data = await cache_get(cache_key)
        if cached_data:
            logger.debug(f"Cache hit for events list (page={page}, size={size})")
            result = _deserialize_events_list(cached_data)
            pages = (result["total"] + size - 1) // size if result["total"] > 0 else 1
            return EventListResponse(
                items=[EventResponse(**item) for item in result["items"]],
                total=result["total"],
                page=result["page"],
                size=result["size"],
                pages=pages,
            )

        logger.debug(f"Cache miss for events list (page={page}, size={size})")

        # Build query
        query = select(Event)
        if upcoming_only:
            query = query.where(Event.start_time >= datetime.utcnow())
        query = query.order_by(Event.start_time.asc())

        # Get total count
        count_query = select(func.count(Event.id))
        if upcoming_only:
            count_query = count_query.where(Event.start_time >= datetime.utcnow())
        total = self.db.execute(count_query).scalar() or 0

        # Apply pagination
        offset = (page - 1) * size
        query = query.offset(offset).limit(size)

        # Execute query
        events = list(self.db.execute(query).scalars().all())

        # Cache the result
        cache_data = _serialize_events_list(events, total, page, size)
        await cache_set(cache_key, cache_data, settings.CACHE_TTL)

        # Calculate total pages
        pages = (total + size - 1) // size if total > 0 else 1

        return EventListResponse(
            items=[EventResponse.model_validate(e) for e in events],
            total=total,
            page=page,
            size=size,
            pages=pages,
        )

    async def get_event(self, event_id: str) -> EventResponse:
        """
        Get event by ID with caching.

        Implements cache-aside pattern:
        1. Check Redis cache for cached event
        2. If cache miss, query database
        3. Cache the result with TTL
        4. Return event

        Args:
            event_id: Event UUID.

        Returns:
            EventResponse with event details.

        Raises:
            EventNotFoundError: If event does not exist.
        """
        cache_key = CACHE_KEY_EVENT.format(event_id=event_id)

        # Try to get from cache
        cached_data = await cache_get(cache_key)
        if cached_data:
            logger.debug(f"Cache hit for event {event_id}")
            event_dict = _deserialize_event(cached_data)
            return EventResponse(**event_dict)

        logger.debug(f"Cache miss for event {event_id}")

        # Query database
        event = self.db.get(Event, event_id)
        if event is None:
            raise EventNotFoundError(f"Event with id {event_id} not found")

        # Cache the result
        cache_data = _serialize_event(event)
        await cache_set(cache_key, cache_data, settings.CACHE_TTL)

        return EventResponse.model_validate(event)

    async def create_event(self, data: EventCreate) -> EventResponse:
        """
        Create a new event with auto-generated tickets.

        Creates the event and automatically generates tickets
        based on total_tickets count.

        Args:
            data: Event creation data.

        Returns:
            EventResponse with created event.
        """
        # Create event
        event = Event(
            id=str(uuid4()),
            title=data.title,
            description=data.description,
            total_tickets=data.total_tickets,
            available_tickets=data.total_tickets,
            price=data.price,
            start_time=data.start_time,
            version=1,
        )

        self.db.add(event)

        # Auto-generate tickets
        tickets = []
        for i in range(1, data.total_tickets + 1):
            ticket = Ticket(
                id=str(uuid4()),
                event_id=event.id,
                seat_number=f"SEAT-{i:04d}",
                status=TicketStatus.AVAILABLE,
            )
            tickets.append(ticket)

        self.db.add_all(tickets)
        self.db.commit()
        self.db.refresh(event)

        logger.info(f"Created event {event.id} with {data.total_tickets} tickets")

        # Invalidate events list cache
        await cache_invalidate_pattern(CACHE_KEY_EVENTS_PATTERN)

        return EventResponse.model_validate(event)

    async def update_event(
        self,
        event_id: str,
        data: EventUpdate,
    ) -> EventResponse:
        """
        Update an event with optimistic locking.

        Uses version field for optimistic locking to prevent
        concurrent update conflicts. Increments version on success.

        Args:
            event_id: Event UUID.
            data: Event update data including current version.

        Returns:
            EventResponse with updated event.

        Raises:
            EventNotFoundError: If event does not exist.
            EventVersionConflictError: If version mismatch (concurrent update).
        """
        # Get event
        event = self.db.get(Event, event_id)
        if event is None:
            raise EventNotFoundError(f"Event with id {event_id} not found")

        # Check version for optimistic locking
        if event.version != data.version:
            raise EventVersionConflictError(f"Version conflict: expected {data.version}, found {event.version}")

        # Update fields
        if data.title is not None:
            event.title = data.title
        if data.description is not None:
            event.description = data.description
        if data.price is not None:
            event.price = data.price
        if data.start_time is not None:
            event.start_time = data.start_time

        # Increment version
        event.version += 1

        self.db.commit()
        self.db.refresh(event)

        logger.info(f"Updated event {event_id}, new version: {event.version}")

        # Invalidate cache
        await self._invalidate_event_cache(event_id)

        return EventResponse.model_validate(event)

    async def delete_event(self, event_id: str) -> None:
        """
        Delete an event if no tickets have been sold.

        Checks if any tickets have SOLD status before deletion.
        If sold tickets exist, deletion is prevented.

        Args:
            event_id: Event UUID.

        Raises:
            EventNotFoundError: If event does not exist.
            EventDeletionError: If event has sold tickets.
        """
        # Get event
        event = self.db.get(Event, event_id)
        if event is None:
            raise EventNotFoundError(f"Event with id {event_id} not found")

        # Check for sold tickets
        sold_tickets_count = (
            self.db.execute(
                select(func.count(Ticket.id))
                .where(Ticket.event_id == event_id)
                .where(Ticket.status == TicketStatus.SOLD)
            ).scalar()
            or 0
        )

        if sold_tickets_count > 0:
            raise EventDeletionError(f"Cannot delete event with {sold_tickets_count} sold tickets")

        # Delete event (cascade will delete tickets)
        self.db.delete(event)
        self.db.commit()

        logger.info(f"Deleted event {event_id}")

        # Invalidate cache
        await self._invalidate_event_cache(event_id)

    async def _invalidate_event_cache(self, event_id: str) -> None:
        """
        Invalidate all cache entries related to an event.

        Invalidates:
        - Specific event cache
        - Events list cache (all pages)

        Args:
            event_id: Event UUID.
        """
        # Delete specific event cache
        event_cache_key = CACHE_KEY_EVENT.format(event_id=event_id)
        await cache_delete(event_cache_key)

        # Invalidate all events list caches
        await cache_invalidate_pattern(CACHE_KEY_EVENTS_PATTERN)

        logger.debug(f"Invalidated cache for event {event_id}")

    def get_event_sync(self, event_id: str) -> Event:
        """
        Get event by ID synchronously (no caching).

        Used internally when cache is not needed.

        Args:
            event_id: Event UUID.

        Returns:
            Event model instance.

        Raises:
            EventNotFoundError: If event does not exist.
        """
        event = self.db.get(Event, event_id)
        if event is None:
            raise EventNotFoundError(f"Event with id {event_id} not found")
        return event
