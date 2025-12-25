"""
TicketHive - Pydantic Schemas Package

This module exports all Pydantic schemas for request/response validation.
"""

from app.schemas.user_schema import (
    LoginRequest,
    RefreshTokenRequest,
    TokenPair,
    TokenPayload,
    UserCreate,
    UserResponse,
)
from app.schemas.event_schema import (
    EventCreate,
    EventUpdate,
    EventResponse,
    EventListResponse,
)
from app.schemas.ticket_schema import (
    TicketResponse,
    TicketWithEventResponse,
    TicketListResponse,
)

__all__ = [
    # User schemas
    "UserCreate",
    "UserResponse",
    "TokenPair",
    "TokenPayload",
    "LoginRequest",
    "RefreshTokenRequest",
    # Event schemas
    "EventCreate",
    "EventUpdate",
    "EventResponse",
    "EventListResponse",
    # Ticket schemas
    "TicketResponse",
    "TicketWithEventResponse",
    "TicketListResponse",
]
