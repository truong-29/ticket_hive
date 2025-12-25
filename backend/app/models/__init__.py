"""
TicketHive - SQLAlchemy Models Package

This module imports all SQLAlchemy models to ensure they are registered
with the Base metadata. This is required for Alembic autogenerate to
detect model changes.

When adding new models:
1. Create the model file in this directory (e.g., user.py)
2. Import the model class here

Example:
    from app.models.user import User
    from app.models.event import Event
    from app.models.ticket import Ticket
    from app.models.order import Order, OrderItem
"""

# Import Base for convenience
from app.db.base import Base, TimestampMixin

# Import all models here for Alembic autogenerate support
from app.models.user import User, UserRole
from app.models.event import Event
from app.models.ticket import Ticket, TicketStatus
from app.models.order import Order, OrderItem, OrderStatus

__all__ = [
    "Base",
    "TimestampMixin",
    "User",
    "UserRole",
    "Event",
    "Ticket",
    "TicketStatus",
    "Order",
    "OrderItem",
    "OrderStatus",
]
