"""
TicketHive - Order and OrderItem Models

SQLAlchemy models for orders and order items.
"""

import enum
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class OrderStatus(str, enum.Enum):
    """Order status enumeration."""

    PENDING = "PENDING"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class Order(Base, TimestampMixin):
    """
    Order model for ticket purchases.

    Attributes:
        id: Unique identifier (UUID)
        user_id: Foreign key to the user who placed the order
        total_amount: Total order amount
        status: Order status (PENDING, PAID, CANCELLED)
        created_at: Timestamp when order was created
        updated_at: Timestamp when order was last updated
    """

    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus),
        default=OrderStatus.PENDING,
        nullable=False,
        index=True,
    )

    # Relationships
    user = relationship("User", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, user_id={self.user_id}, status={self.status}, total={self.total_amount})>"


class OrderItem(Base):
    """
    OrderItem model for individual tickets in an order.

    Attributes:
        id: Unique identifier (UUID)
        order_id: Foreign key to the order
        ticket_id: Foreign key to the ticket (unique - each ticket can only be in one order)
        price: Price of the ticket at time of purchase
        created_at: Timestamp when order item was created
    """

    __tablename__ = "order_items"

    # Table indexes for performance optimization
    __table_args__ = (Index("ix_order_items_order_id_ticket_id", "order_id", "ticket_id"),)

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    ticket_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # Each ticket can only be in one order
        index=True,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    order = relationship("Order", back_populates="items")
    ticket = relationship("Ticket", back_populates="order_item")

    def __repr__(self) -> str:
        return f"<OrderItem(id={self.id}, order_id={self.order_id}, ticket_id={self.ticket_id})>"
