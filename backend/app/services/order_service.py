"""
TicketHive - Order Service

Business logic for order management with concurrency control.
Implements distributed locking and database transactions for safe ticket booking.

Requirements:
- 17.1: Acquire distributed lock on event_id using Redis Redlock
- 17.3: Use database transaction with SELECT FOR UPDATE
- 17.4: Update ticket status and decrement available_tickets
- 17.5: Handle concurrent booking conflicts
- 17.6: Release distributed lock after transaction
- 18.1: Create Order with status PENDING
- 18.2: Update Order status to PAID
- 18.3: Cancel order within 15 minutes
- 18.4: Calculate total_amount based on ticket prices
- 21.1: Queue email notification task after successful booking
- 21.3: Ensure API response time < 200ms (async email)
- 23.1, 23.2: Record booking metrics
"""

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.models.event import Event
from app.models.order import Order, OrderItem, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.models.user import User
from app.services.lock_service import event_lock, LockAcquisitionError
from app.db.redis import cache_delete, cache_invalidate_pattern

logger = logging.getLogger(__name__)


# Import metrics (lazy to avoid circular imports)
def _get_metrics():
    """Lazy import of metrics module."""
    try:
        from app.core.metrics import (
            record_booking_success,
            record_booking_failure,
            record_order_status_change,
            record_order_amount,
        )

        return record_booking_success, record_booking_failure, record_order_status_change, record_order_amount
    except ImportError:
        return None, None, None, None


# Order cancellation window in minutes
ORDER_CANCELLATION_WINDOW_MINUTES = 15


class OrderServiceError(Exception):
    """Base exception for order service errors."""

    pass


class TicketsUnavailableError(OrderServiceError):
    """Raised when requested tickets are not available."""

    pass


class EventNotFoundError(OrderServiceError):
    """Raised when event is not found."""

    pass


class OrderNotFoundError(OrderServiceError):
    """Raised when order is not found."""

    pass


class OrderCancellationError(OrderServiceError):
    """Raised when order cannot be cancelled."""

    pass


class OrderPaymentError(OrderServiceError):
    """Raised when payment confirmation fails."""

    pass


class ServiceUnavailableError(OrderServiceError):
    """Raised when service is temporarily unavailable (e.g., lock timeout)."""

    pass


class OrderService:
    """
    Service for order management operations.

    Implements distributed locking and database transactions
    for safe concurrent ticket booking.
    """

    def __init__(self, db: Session):
        """
        Initialize order service.

        Args:
            db: SQLAlchemy database session.
        """
        self.db = db

    async def book_tickets(
        self,
        user_id: str,
        event_id: str,
        ticket_ids: list[str] | None = None,
        quantity: int | None = None,
    ) -> Order:
        """
        Book tickets with distributed locking and database transaction.

        Flow:
        1. Acquire Redis distributed lock on event_id
        2. Begin database transaction
        3. SELECT FOR UPDATE on requested tickets
        4. Verify tickets are AVAILABLE
        5. Update ticket status to BOOKED
        6. Create Order and OrderItems
        7. Decrement event.available_tickets
        8. Commit transaction
        9. Release lock (automatic via context manager)

        Args:
            user_id: User ID making the booking.
            event_id: Event ID to book tickets for.
            ticket_ids: List of ticket IDs to book (optional).
            quantity: Number of tickets to book (alternative to ticket_ids).

        Returns:
            Created Order with items.

        Raises:
            ServiceUnavailableError: If lock cannot be acquired.
            EventNotFoundError: If event does not exist.
            TicketsUnavailableError: If tickets are not available.
        """
        start_time = time.time()
        record_booking_success, record_booking_failure, _, _ = _get_metrics()

        try:
            async with event_lock(event_id):
                order = self._book_tickets_with_lock(
                    user_id=user_id,
                    event_id=event_id,
                    ticket_ids=ticket_ids,
                    quantity=quantity,
                )

                # Record successful booking metrics
                duration = time.time() - start_time
                ticket_count = len(order.items) if order.items else (quantity or len(ticket_ids or []))
                if record_booking_success:
                    record_booking_success(event_id, ticket_count, duration)

                return order

        except LockAcquisitionError as e:
            # Record lock timeout failure
            duration = time.time() - start_time
            if record_booking_failure:
                record_booking_failure(event_id, "lock_timeout", duration)
            logger.warning(f"Lock acquisition failed for event {event_id}: {e}")
            raise ServiceUnavailableError("Service temporarily unavailable, please retry") from e
        except TicketsUnavailableError:
            # Record tickets unavailable failure
            duration = time.time() - start_time
            if record_booking_failure:
                record_booking_failure(event_id, "tickets_unavailable", duration)
            raise
        except EventNotFoundError:
            # Record event not found failure
            duration = time.time() - start_time
            if record_booking_failure:
                record_booking_failure(event_id, "event_not_found", duration)
            raise
        except Exception:
            # Record unexpected failure
            duration = time.time() - start_time
            if record_booking_failure:
                record_booking_failure(event_id, "unexpected_error", duration)
            raise

    def _book_tickets_with_lock(
        self,
        user_id: str,
        event_id: str,
        ticket_ids: list[str] | None = None,
        quantity: int | None = None,
    ) -> Order:
        """
        Internal method to book tickets within a distributed lock.

        Uses SELECT FOR UPDATE for pessimistic locking at database level.
        Supports both specific ticket_ids or quantity-based booking.
        """
        # Verify event exists
        event = self.db.get(Event, event_id)
        if event is None:
            raise EventNotFoundError(f"Event with id {event_id} not found")

        if ticket_ids:
            # Book specific tickets by ID
            tickets_query = (
                select(Ticket).where(Ticket.id.in_(ticket_ids)).where(Ticket.event_id == event_id).with_for_update()
            )
            tickets = list(self.db.execute(tickets_query).scalars().all())

            # Verify all requested tickets exist
            if len(tickets) != len(ticket_ids):
                found_ids = {str(t.id) for t in tickets}
                missing_ids = set(ticket_ids) - found_ids
                raise TicketsUnavailableError(f"Tickets not found: {missing_ids}")

            # Verify all tickets are AVAILABLE
            unavailable_tickets = [t for t in tickets if t.status != TicketStatus.AVAILABLE]
            if unavailable_tickets:
                unavailable_ids = [str(t.id) for t in unavailable_tickets]
                raise TicketsUnavailableError(f"Tickets no longer available: {unavailable_ids}")
        elif quantity:
            # Book by quantity - select first N available tickets
            tickets_query = (
                select(Ticket)
                .where(Ticket.event_id == event_id)
                .where(Ticket.status == TicketStatus.AVAILABLE)
                .with_for_update()
                .limit(quantity)
            )
            tickets = list(self.db.execute(tickets_query).scalars().all())

            # Verify we got enough tickets
            if len(tickets) < quantity:
                raise TicketsUnavailableError(f"Only {len(tickets)} tickets available, requested {quantity}")
        else:
            raise TicketsUnavailableError("Either ticket_ids or quantity must be provided")

        # Calculate total amount
        total_amount = event.price * len(tickets)

        # Create order
        order = Order(
            id=str(uuid4()),
            user_id=user_id,
            total_amount=total_amount,
            status=OrderStatus.PENDING,
        )
        self.db.add(order)

        # Update ticket status and create order items
        for ticket in tickets:
            ticket.status = TicketStatus.BOOKED

            order_item = OrderItem(
                id=str(uuid4()),
                order_id=order.id,
                ticket_id=str(ticket.id),  # Ensure ticket_id is string
                price=event.price,  # Store ticket price at time of purchase
            )
            self.db.add(order_item)

        # Decrement available_tickets on event
        event.available_tickets -= len(tickets)

        # Commit transaction
        self.db.commit()
        self.db.refresh(order)

        logger.info(f"Created order {order.id} for user {user_id} " f"with {len(tickets)} tickets for event {event_id}")

        # Invalidate event cache to ensure consistent available_tickets display
        self._invalidate_event_cache_sync(event_id)

        # Queue email notification asynchronously (Requirements 21.1, 21.3)
        # This ensures API response time < 200ms by not waiting for email
        self._queue_booking_confirmation_email(
            order=order,
            user_id=user_id,
            event=event,
            ticket_count=len(tickets),
        )

        return order

    async def confirm_payment(self, order_id: str, user_id: str) -> Order:
        """
        Confirm payment for an order.

        Updates order status to PAID and ticket status to SOLD.

        Args:
            order_id: Order ID to confirm payment for.
            user_id: User ID (for authorization check).

        Returns:
            Updated Order.

        Raises:
            OrderNotFoundError: If order does not exist.
            OrderPaymentError: If order cannot be paid (wrong status).
        """
        order = self.db.get(Order, order_id)
        if order is None:
            raise OrderNotFoundError(f"Order with id {order_id} not found")

        # Verify ownership
        if order.user_id != user_id:
            raise OrderNotFoundError(f"Order with id {order_id} not found")

        # Verify order is in PENDING status
        if order.status != OrderStatus.PENDING:
            raise OrderPaymentError(f"Cannot confirm payment for order with status {order.status}")

        # Store previous status for metrics
        previous_status = order.status.value

        # Update order status
        order.status = OrderStatus.PAID

        # Update ticket status to SOLD
        for item in order.items:
            ticket = self.db.get(Ticket, item.ticket_id)
            if ticket:
                ticket.status = TicketStatus.SOLD

        self.db.commit()
        self.db.refresh(order)

        # Record order status change metrics
        _, _, record_order_status_change, record_order_amount = _get_metrics()
        if record_order_status_change:
            record_order_status_change(previous_status, OrderStatus.PAID.value)
        if record_order_amount:
            record_order_amount(float(order.total_amount))

        logger.info(f"Payment confirmed for order {order_id}")

        # Queue payment confirmation email
        event_title = None
        if order.items and order.items[0].ticket:
            event = self.db.get(Event, order.items[0].ticket.event_id)
            if event:
                event_title = event.title

        self._queue_payment_confirmation_email(
            order=order,
            user_id=user_id,
            event_title=event_title,
        )

        return order

    def _validate_order_for_cancellation(self, order: Order, user_id: str) -> None:
        """
        Validate that an order can be cancelled.

        Rules:
        - PENDING orders can be cancelled anytime (not yet paid)
        - PAID orders can only be cancelled within 15 minutes (refund policy)
        - CANCELLED/EXPIRED orders cannot be cancelled

        Args:
            order: Order to validate.
            user_id: User ID for ownership check.

        Raises:
            OrderNotFoundError: If order doesn't belong to user.
            OrderCancellationError: If order cannot be cancelled.
        """
        # Verify ownership
        if order.user_id != user_id:
            raise OrderNotFoundError(f"Order with id {order.id} not found")

        # PENDING orders can be cancelled anytime
        if order.status == OrderStatus.PENDING:
            return

        # PAID orders have a cancellation window (refund policy)
        if order.status == OrderStatus.PAID:
            cancellation_deadline = order.created_at + timedelta(minutes=ORDER_CANCELLATION_WINDOW_MINUTES)
            now = datetime.now(timezone.utc)
            if cancellation_deadline.tzinfo is None:
                cancellation_deadline = cancellation_deadline.replace(tzinfo=timezone.utc)
            if now > cancellation_deadline:
                raise OrderCancellationError(
                    f"Refund window expired. Paid orders can only be cancelled "
                    f"within {ORDER_CANCELLATION_WINDOW_MINUTES} minutes."
                )
            return

        # Other statuses (CANCELLED, EXPIRED) cannot be cancelled
        raise OrderCancellationError(f"Cannot cancel order with status {order.status}")

    def _return_tickets_to_available(self, order: Order) -> tuple[list[Ticket], str | None]:
        """
        Return tickets from an order to AVAILABLE status.

        Args:
            order: Order containing tickets to return.

        Returns:
            Tuple of (tickets_returned, event_id).
        """
        event_id = None
        tickets_to_return = []

        for item in order.items:
            ticket = self.db.get(Ticket, item.ticket_id)
            if ticket:
                tickets_to_return.append(ticket)
                ticket.status = TicketStatus.AVAILABLE
                if event_id is None:
                    event_id = str(ticket.event_id)

        # Increment available_tickets on event
        if event_id:
            event = self.db.get(Event, event_id)
            if event:
                event.available_tickets += len(tickets_to_return)

        return tickets_to_return, event_id

    async def cancel_order(self, order_id: str, user_id: str) -> Order:
        """
        Cancel an order.

        Rules:
        - PENDING orders can be cancelled anytime (not yet paid)
        - PAID orders can only be cancelled within 15 minutes (refund policy)

        Returns tickets to AVAILABLE status and increments
        event.available_tickets.

        Args:
            order_id: Order ID to cancel.
            user_id: User ID (for authorization check).

        Returns:
            Updated Order with CANCELLED status.

        Raises:
            OrderNotFoundError: If order does not exist.
            OrderCancellationError: If order cannot be cancelled.
        """
        order = self.db.get(Order, order_id)
        if order is None:
            raise OrderNotFoundError(f"Order with id {order_id} not found")

        self._validate_order_for_cancellation(order, user_id)

        # Store previous status for metrics
        previous_status = order.status.value

        # Update order status and return tickets
        order.status = OrderStatus.CANCELLED
        tickets_returned, event_id = self._return_tickets_to_available(order)

        self.db.commit()
        self.db.refresh(order)

        # Invalidate event cache to ensure consistent available_tickets display
        if event_id:
            self._invalidate_event_cache_sync(event_id)

        # Record metrics and log
        _, _, record_order_status_change, _ = _get_metrics()
        if record_order_status_change:
            record_order_status_change(previous_status, OrderStatus.CANCELLED.value)
        logger.info(f"Cancelled order {order_id}, returned {len(tickets_returned)} tickets")

        # Queue cancellation email
        event_title = self._get_event_title(event_id) if event_id else None
        self._queue_cancellation_email(order=order, user_id=user_id, event_title=event_title)

        return order

    def _get_event_title(self, event_id: str) -> str | None:
        """Get event title by ID."""
        event = self.db.get(Event, event_id)
        return event.title if event else None

    def _invalidate_event_cache_sync(self, event_id: str) -> None:
        """
        Invalidate event cache after booking/cancellation.
        
        This ensures consistent available_tickets display across
        list and detail pages.
        """
        import asyncio
        
        async def _invalidate():
            # Delete specific event cache
            await cache_delete(f"event:{event_id}")
            # Invalidate all events list caches
            await cache_invalidate_pattern("events:*")
            logger.debug(f"Invalidated cache for event {event_id}")
        
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(_invalidate())
            else:
                loop.run_until_complete(_invalidate())
        except RuntimeError:
            # No event loop, create new one
            asyncio.run(_invalidate())

    async def get_order(self, order_id: str, user_id: str) -> Order:
        """
        Get order by ID.

        Args:
            order_id: Order ID.
            user_id: User ID (for authorization check).

        Returns:
            Order with items.

        Raises:
            OrderNotFoundError: If order does not exist or belongs to another user.
        """
        order = self.db.get(Order, order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError(f"Order with id {order_id} not found")

        return order

    async def list_user_orders(
        self,
        user_id: str,
        page: int = 1,
        size: int = 10,
    ) -> tuple[list[Order], int]:
        """
        List orders for a user with pagination.

        Args:
            user_id: User ID.
            page: Page number (1-indexed).
            size: Number of items per page.

        Returns:
            Tuple of (orders list, total count).
        """
        # Get total count
        count_query = select(func.count(Order.id)).where(Order.user_id == user_id)
        total = self.db.execute(count_query).scalar() or 0

        # Get orders with pagination
        offset = (page - 1) * size
        orders_query = (
            select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()).offset(offset).limit(size)
        )
        orders = list(self.db.execute(orders_query).scalars().all())

        return orders, total

    def _queue_booking_confirmation_email(
        self,
        order: Order,
        user_id: str,
        event: Event,
        ticket_count: int,
    ) -> None:
        """
        Queue booking confirmation email task asynchronously.

        This method queues the email task to Celery without waiting,
        ensuring the API response time remains < 200ms.

        Args:
            order: The created order.
            user_id: User ID who made the booking.
            event: The event being booked.
            ticket_count: Number of tickets booked.
        """
        try:
            # Import here to avoid circular imports
            from app.tasks.email_tasks import send_booking_confirmation

            # Get user email
            user = self.db.get(User, user_id)
            if not user:
                logger.warning(f"User {user_id} not found for email notification")
                return

            # Queue email task asynchronously (non-blocking)
            send_booking_confirmation.delay(
                order_id=str(order.id),
                user_email=user.email,
                user_name=None,  # Could be added if User model has name field
                event_title=event.title,
                ticket_count=ticket_count,
                total_amount=str(order.total_amount),
            )

            logger.debug(f"Queued booking confirmation email for order {order.id}")

        except Exception as e:
            # Log error but don't fail the booking
            # Email is non-critical - booking should still succeed
            logger.error(f"Failed to queue booking confirmation email for order {order.id}: {e}")

    def _queue_cancellation_email(
        self,
        order: Order,
        user_id: str,
        event_title: Optional[str] = None,
    ) -> None:
        """
        Queue order cancellation email task asynchronously.

        Args:
            order: The cancelled order.
            user_id: User ID who cancelled.
            event_title: Optional event title.
        """
        try:
            from app.tasks.email_tasks import send_order_cancellation

            user = self.db.get(User, user_id)
            if not user:
                logger.warning(f"User {user_id} not found for cancellation email")
                return

            send_order_cancellation.delay(
                order_id=str(order.id),
                user_email=user.email,
                user_name=None,
                event_title=event_title,
                refund_amount=str(order.total_amount),
            )

            logger.debug(f"Queued cancellation email for order {order.id}")

        except Exception as e:
            logger.error(f"Failed to queue cancellation email: {e}")

    def _queue_payment_confirmation_email(
        self,
        order: Order,
        user_id: str,
        event_title: Optional[str] = None,
    ) -> None:
        """
        Queue payment confirmation email task asynchronously.

        Args:
            order: The paid order.
            user_id: User ID who paid.
            event_title: Optional event title.
        """
        try:
            from app.tasks.email_tasks import send_payment_confirmation

            user = self.db.get(User, user_id)
            if not user:
                logger.warning(f"User {user_id} not found for payment email")
                return

            send_payment_confirmation.delay(
                order_id=str(order.id),
                user_email=user.email,
                user_name=None,
                event_title=event_title,
                total_amount=str(order.total_amount),
            )

            logger.debug(f"Queued payment confirmation email for order {order.id}")

        except Exception as e:
            logger.error(f"Failed to queue payment email: {e}")
