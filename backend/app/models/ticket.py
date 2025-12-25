"""
TicketHive - Ticket Model

SQLAlchemy model for tickets with status tracking.
"""

import enum
from uuid import uuid4

from sqlalchemy import Enum, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class TicketStatus(str, enum.Enum):
    """Ticket status enumeration."""

    AVAILABLE = "AVAILABLE"
    BOOKED = "BOOKED"
    SOLD = "SOLD"


class Ticket(Base, TimestampMixin):
    """
    Ticket model for event tickets.

    Attributes:
        id: Unique identifier (UUID)
        event_id: Foreign key to the event
        seat_number: Seat number or identifier
        status: Ticket status (AVAILABLE, BOOKED, SOLD)
        created_at: Timestamp when ticket was created
        updated_at: Timestamp when ticket was last updated
    """

    __tablename__ = "tickets"

    # Table indexes for performance optimization
    __table_args__ = (Index("ix_tickets_event_id_status", "event_id", "status"),)

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    event_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    seat_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    status: Mapped[TicketStatus] = mapped_column(
        Enum(TicketStatus),
        default=TicketStatus.AVAILABLE,
        nullable=False,
        index=True,
    )

    # Relationships
    event = relationship("Event", back_populates="tickets")
    order_item = relationship("OrderItem", back_populates="ticket", uselist=False)

    def __repr__(self) -> str:
        return f"<Ticket(id={self.id}, seat={self.seat_number}, status={self.status})>"
