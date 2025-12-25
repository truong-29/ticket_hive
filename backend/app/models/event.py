"""
TicketHive - Event Model

SQLAlchemy model for events with optimistic locking support.
"""

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import DateTime, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Event(Base, TimestampMixin):
    """
    Event model for ticket sales.

    Attributes:
        id: Unique identifier (UUID)
        title: Event title
        description: Event description (optional)
        total_tickets: Total number of tickets for the event
        available_tickets: Number of tickets still available
        price: Ticket price
        start_time: Event start date/time
        version: Version field for optimistic locking
        created_at: Timestamp when event was created
        updated_at: Timestamp when event was last updated
    """

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    total_tickets: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    available_tickets: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    # Version field for optimistic locking
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    # Relationships
    tickets = relationship("Ticket", back_populates="event", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Event(id={self.id}, title={self.title}, available={self.available_tickets}/{self.total_tickets})>"
