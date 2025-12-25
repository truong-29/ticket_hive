"""
TicketHive - Event Pydantic Schemas

Pydantic models for event-related request/response validation.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    """Schema for event creation request."""

    title: str = Field(..., min_length=1, max_length=255, description="Event title")
    description: Optional[str] = Field(None, description="Event description")
    total_tickets: int = Field(..., gt=0, description="Total number of tickets")
    price: Decimal = Field(..., gt=0, description="Ticket price")
    start_time: datetime = Field(..., description="Event start date/time")


class EventUpdate(BaseModel):
    """Schema for event update request."""

    title: Optional[str] = Field(None, min_length=1, max_length=255, description="Event title")
    description: Optional[str] = Field(None, description="Event description")
    price: Optional[Decimal] = Field(None, gt=0, description="Ticket price")
    start_time: Optional[datetime] = Field(None, description="Event start date/time")
    version: int = Field(..., description="Current version for optimistic locking")


class EventResponse(BaseModel):
    """Schema for event response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: Optional[str] = None
    total_tickets: int
    available_tickets: int
    price: Decimal
    start_time: datetime
    version: int
    created_at: datetime
    updated_at: Optional[datetime] = None


class EventListResponse(BaseModel):
    """Schema for paginated event list response."""

    items: list[EventResponse]
    total: int
    page: int
    size: int
    pages: int
