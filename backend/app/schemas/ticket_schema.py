"""
TicketHive - Ticket Pydantic Schemas

Pydantic models for ticket-related request/response validation.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from app.models.ticket import TicketStatus


class TicketResponse(BaseModel):
    """Schema for ticket response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    seat_number: str
    status: TicketStatus
    created_at: datetime
    updated_at: Optional[datetime] = None


class TicketWithEventResponse(BaseModel):
    """Schema for ticket response with event details."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    seat_number: str
    status: TicketStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    # Event details will be populated when needed
    event_title: Optional[str] = None
    event_start_time: Optional[datetime] = None


class TicketListResponse(BaseModel):
    """Schema for ticket list response."""

    items: list[TicketResponse]
    total: int
