"""
TicketHive - Event API Endpoints

Provides event management endpoints for public listing and admin CRUD operations.

Requirements: 15.1, 15.2, 15.3, 16.1, 16.5
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_admin
from app.models.user import User
from app.schemas.event_schema import (
    EventCreate,
    EventUpdate,
    EventResponse,
    EventListResponse,
)
from app.services.event_service import (
    EventService,
    EventNotFoundError,
    EventVersionConflictError,
    EventDeletionError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["Events"])


@router.get(
    "",
    response_model=EventListResponse,
    summary="List events",
    description="Get paginated list of upcoming events. Public endpoint.",
)
async def list_events(
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    size: int = Query(10, ge=1, le=100, description="Items per page"),
) -> EventListResponse:
    """
    List upcoming events with pagination.

    - **page**: Page number (default: 1)
    - **size**: Number of items per page (default: 10, max: 100)

    Returns paginated list of upcoming events sorted by start_time.

    Requirements: 16.1, 16.5
    """
    event_service = EventService(db)
    return await event_service.list_events(page=page, size=size)


@router.get(
    "/{event_id}",
    response_model=EventResponse,
    summary="Get event details",
    description="Get details of a specific event by ID. Public endpoint.",
)
async def get_event(
    event_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> EventResponse:
    """
    Get event details by ID.

    - **event_id**: Event UUID

    Returns event details including available ticket count.

    Requirements: 16.5
    """
    event_service = EventService(db)

    try:
        return await event_service.get_event(event_id)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id {event_id} not found",
        )


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create event (Admin only)",
    description="Create a new event with auto-generated tickets. Admin only.",
)
async def create_event(
    event_data: EventCreate,
    db: Annotated[Session, Depends(get_db)],
    admin: Annotated[User, Depends(get_current_admin)],
) -> EventResponse:
    """
    Create a new event.

    - **title**: Event title (required)
    - **description**: Event description (optional)
    - **total_tickets**: Number of tickets to generate (required, > 0)
    - **price**: Ticket price (required, > 0)
    - **start_time**: Event start date/time (required)

    Automatically generates tickets based on total_tickets count.

    Requirements: 15.1, 15.4
    """
    event_service = EventService(db)

    logger.info(f"Admin {admin.id} creating event: {event_data.title}")
    return await event_service.create_event(event_data)


@router.put(
    "/{event_id}",
    response_model=EventResponse,
    summary="Update event (Admin only)",
    description="Update an existing event with optimistic locking. Admin only.",
)
async def update_event(
    event_id: str,
    event_data: EventUpdate,
    db: Annotated[Session, Depends(get_db)],
    admin: Annotated[User, Depends(get_current_admin)],
) -> EventResponse:
    """
    Update an existing event.

    - **event_id**: Event UUID
    - **title**: New event title (optional)
    - **description**: New event description (optional)
    - **price**: New ticket price (optional)
    - **start_time**: New event start date/time (optional)
    - **version**: Current version for optimistic locking (required)

    Uses optimistic locking to prevent concurrent update conflicts.
    Version is incremented on successful update.

    Requirements: 15.2
    """
    event_service = EventService(db)

    try:
        logger.info(f"Admin {admin.id} updating event: {event_id}")
        return await event_service.update_event(event_id, event_data)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id {event_id} not found",
        )
    except EventVersionConflictError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )


@router.delete(
    "/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete event (Admin only)",
    description="Delete an event if no tickets have been sold. Admin only.",
)
async def delete_event(
    event_id: str,
    db: Annotated[Session, Depends(get_db)],
    admin: Annotated[User, Depends(get_current_admin)],
) -> None:
    """
    Delete an event.

    - **event_id**: Event UUID

    Event can only be deleted if no tickets have been sold.

    Requirements: 15.3
    """
    event_service = EventService(db)

    try:
        logger.info(f"Admin {admin.id} deleting event: {event_id}")
        await event_service.delete_event(event_id)
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id {event_id} not found",
        )
    except EventDeletionError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete event with sold tickets",
        )
