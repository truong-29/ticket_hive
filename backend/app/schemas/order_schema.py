"""
TicketHive - Order Pydantic Schemas

Pydantic models for order-related request/response validation.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.order import OrderStatus


class BookingRequest(BaseModel):
    """Schema for ticket booking request."""

    event_id: str = Field(..., description="Event ID to book tickets for")
    ticket_ids: list[str] | None = Field(
        None, min_length=1, description="List of specific ticket IDs to book (optional)"
    )
    quantity: int | None = Field(None, ge=1, le=10, description="Number of tickets to book (alternative to ticket_ids)")

    def model_post_init(self, __context):
        """Validate that either ticket_ids or quantity is provided."""
        if not self.ticket_ids and not self.quantity:
            raise ValueError("Either ticket_ids or quantity must be provided")
        if self.ticket_ids and self.quantity:
            raise ValueError("Provide either ticket_ids or quantity, not both")


class OrderItemResponse(BaseModel):
    """Schema for order item response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    ticket_id: str
    created_at: datetime
    # Optional ticket details
    seat_number: Optional[str] = None


class OrderItemWithTicketResponse(BaseModel):
    """Schema for order item response with ticket details."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    ticket_id: str
    created_at: datetime
    seat_number: str
    event_title: Optional[str] = None
    event_start_time: Optional[datetime] = None


class OrderResponse(BaseModel):
    """Schema for order response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    total_amount: Decimal
    status: OrderStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    items: list[OrderItemResponse] = []


class OrderDetailResponse(BaseModel):
    """Schema for detailed order response with ticket information."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    total_amount: Decimal
    status: OrderStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    items: list[OrderItemWithTicketResponse] = []
    event_title: Optional[str] = None
    event_start_time: Optional[datetime] = None


class OrderListResponse(BaseModel):
    """Schema for paginated order list response."""

    items: list[OrderResponse]
    total: int
    page: int
    size: int
    pages: int


class OrderCancelRequest(BaseModel):
    """Schema for order cancellation request."""

    reason: Optional[str] = Field(None, max_length=500, description="Cancellation reason")


class PaymentConfirmRequest(BaseModel):
    """Schema for payment confirmation request."""

    payment_method: str = Field(..., description="Payment method used")
    transaction_id: Optional[str] = Field(None, description="External transaction ID")
