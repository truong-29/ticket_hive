"""
Property-based tests for Order Service.

Tests correctness properties defined in the design document for order management
and ticket booking with concurrency control.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch, AsyncMock
from uuid import uuid4

import pytest
from hypothesis import given, strategies as st, assume, settings

from app.models.event import Event
from app.models.order import Order, OrderItem, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.services.order_service import (
    OrderService,
    TicketsUnavailableError,
    EventNotFoundError,
    OrderNotFoundError,
    OrderCancellationError,
    OrderPaymentError,
    ServiceUnavailableError,
)


# ============================================================================
# Strategies for generating test data
# ============================================================================

# Strategy for valid ticket counts (for booking)
valid_booking_count_strategy = st.integers(min_value=1, max_value=10)

# Strategy for valid prices
valid_price_strategy = st.decimals(
    min_value=Decimal("0.01"),
    max_value=Decimal("9999.99"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)

# Strategy for available tickets count
available_tickets_strategy = st.integers(min_value=1, max_value=100)


# ============================================================================
# Helper functions
# ============================================================================


def create_mock_event(
    event_id: str,
    total_tickets: int,
    available_tickets: int,
    price: Decimal,
) -> Event:
    """Create a mock Event object."""
    event = Event(
        id=event_id,
        title="Test Event",
        description="Test event description",
        total_tickets=total_tickets,
        available_tickets=available_tickets,
        price=price,
        start_time=datetime.utcnow() + timedelta(days=7),
        version=1,
    )
    event.created_at = datetime.utcnow()
    return event


def create_mock_tickets(
    event_id: str,
    count: int,
    status: TicketStatus = TicketStatus.AVAILABLE,
) -> list[Ticket]:
    """Create mock Ticket objects."""
    tickets = []
    for i in range(count):
        ticket = Ticket(
            id=str(uuid4()),
            event_id=event_id,
            seat_number=f"SEAT-{i+1:04d}",
            status=status,
        )
        ticket.created_at = datetime.utcnow()
        tickets.append(ticket)
    return tickets


def create_mock_order(
    order_id: str,
    user_id: str,
    total_amount: Decimal,
    status: OrderStatus = OrderStatus.PENDING,
    created_at: datetime = None,
) -> Order:
    """Create a mock Order object."""
    order = Order(
        id=order_id,
        user_id=user_id,
        total_amount=total_amount,
        status=status,
    )
    order.created_at = created_at or datetime.utcnow()
    order.items = []
    return order


# ============================================================================
# Property 16: Booking Decrements Available Tickets
# ============================================================================


class TestBookingDecrementsAvailableTickets:
    """
    **Feature: infrastructure-setup, Property 16: Booking Decrements Available Tickets**
    **Validates: Requirements 17.4**

    For any successful booking of N tickets, the event's available_tickets
    SHALL decrease by exactly N.
    """

    @given(
        available_tickets=available_tickets_strategy,
        tickets_to_book=valid_booking_count_strategy,
        price=valid_price_strategy,
    )
    @pytest.mark.asyncio
    async def test_booking_decrements_available_tickets_by_exact_count(
        self,
        available_tickets: int,
        tickets_to_book: int,
        price: Decimal,
    ):
        """
        **Feature: infrastructure-setup, Property 16: Booking Decrements Available Tickets**
        **Validates: Requirements 17.4**

        For any successful booking of N tickets, available_tickets SHALL
        decrease by exactly N.
        """
        # Ensure we don't try to book more tickets than available
        assume(tickets_to_book <= available_tickets)

        # Setup
        event_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock event
        event = create_mock_event(
            event_id=event_id,
            total_tickets=available_tickets,
            available_tickets=available_tickets,
            price=price,
        )
        initial_available = event.available_tickets

        # Create mock tickets
        tickets = create_mock_tickets(event_id, tickets_to_book)
        ticket_ids = [t.id for t in tickets]

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return event
        def mock_get(model, id):
            if model == Event and id == event_id:
                return event
            return None

        mock_db.get = MagicMock(side_effect=mock_get)

        # Mock execute for SELECT FOR UPDATE query
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = tickets
        mock_execute_result = MagicMock()
        mock_execute_result.scalars.return_value = mock_scalars
        mock_db.execute = MagicMock(return_value=mock_execute_result)

        # Track added objects
        added_objects = []
        mock_db.add = MagicMock(side_effect=lambda obj: added_objects.append(obj))
        mock_db.commit = MagicMock()
        mock_db.refresh = MagicMock()

        # Create order service
        order_service = OrderService(mock_db)

        # Mock the event_lock context manager
        with patch("app.services.order_service.event_lock") as mock_lock:
            # Create async context manager mock
            mock_lock.return_value.__aenter__ = AsyncMock()
            mock_lock.return_value.__aexit__ = AsyncMock()

            # Execute booking
            order = await order_service.book_tickets(
                user_id=user_id,
                event_id=event_id,
                ticket_ids=ticket_ids,
            )

        # Verify available_tickets decreased by exactly N
        assert event.available_tickets == initial_available - tickets_to_book

        # Verify order was created
        assert order is not None
        assert order.user_id == user_id

        # Verify all tickets were updated to BOOKED status
        for ticket in tickets:
            assert ticket.status == TicketStatus.BOOKED


# ============================================================================
# Property 17: No Overselling (Concurrency Safety)
# ============================================================================


class TestNoOverselling:
    """
    **Feature: infrastructure-setup, Property 17: No Overselling (Concurrency Safety)**
    **Validates: Requirements 17.5, 17.7**

    For any number of concurrent booking requests where total requested
    tickets exceed available_tickets, the system SHALL allow exactly
    available_tickets bookings to succeed and reject the rest with HTTP 409.
    """

    @given(
        available_tickets=st.integers(min_value=1, max_value=10),
        tickets_to_book=st.integers(min_value=1, max_value=5),
    )
    @pytest.mark.asyncio
    async def test_booking_unavailable_tickets_raises_error(
        self,
        available_tickets: int,
        tickets_to_book: int,
    ):
        """
        **Feature: infrastructure-setup, Property 17: No Overselling (Concurrency Safety)**
        **Validates: Requirements 17.5, 17.7**

        For any booking attempt where tickets are not AVAILABLE,
        TicketsUnavailableError SHALL be raised.
        """
        # Setup
        event_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock event
        event = create_mock_event(
            event_id=event_id,
            total_tickets=available_tickets,
            available_tickets=0,  # No tickets available
            price=Decimal("50.00"),
        )

        # Create mock tickets that are already BOOKED
        tickets = create_mock_tickets(event_id, tickets_to_book, status=TicketStatus.BOOKED)
        ticket_ids = [t.id for t in tickets]

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return event
        def mock_get(model, id):
            if model == Event and id == event_id:
                return event
            return None

        mock_db.get = MagicMock(side_effect=mock_get)

        # Mock execute for SELECT FOR UPDATE query
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = tickets
        mock_execute_result = MagicMock()
        mock_execute_result.scalars.return_value = mock_scalars
        mock_db.execute = MagicMock(return_value=mock_execute_result)

        # Create order service
        order_service = OrderService(mock_db)

        # Test the internal method directly (bypassing lock)
        # This tests the core booking logic without distributed lock complexity
        with pytest.raises(TicketsUnavailableError):
            order_service._book_tickets_with_lock(
                user_id=user_id,
                event_id=event_id,
                ticket_ids=ticket_ids,
            )

    @given(
        tickets_to_book=st.integers(min_value=1, max_value=10),
    )
    @pytest.mark.asyncio
    async def test_booking_nonexistent_tickets_raises_error(
        self,
        tickets_to_book: int,
    ):
        """
        **Feature: infrastructure-setup, Property 17: No Overselling (Concurrency Safety)**
        **Validates: Requirements 17.5, 17.7**

        For any booking attempt with ticket IDs that don't exist,
        TicketsUnavailableError SHALL be raised.
        """
        # Setup
        event_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock event
        event = create_mock_event(
            event_id=event_id,
            total_tickets=100,
            available_tickets=100,
            price=Decimal("50.00"),
        )

        # Generate random ticket IDs that don't exist
        ticket_ids = [str(uuid4()) for _ in range(tickets_to_book)]

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return event
        def mock_get(model, id):
            if model == Event and id == event_id:
                return event
            return None

        mock_db.get = MagicMock(side_effect=mock_get)

        # Mock execute for SELECT FOR UPDATE query - return empty list
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []  # No tickets found
        mock_execute_result = MagicMock()
        mock_execute_result.scalars.return_value = mock_scalars
        mock_db.execute = MagicMock(return_value=mock_execute_result)

        # Create order service
        order_service = OrderService(mock_db)

        # Test the internal method directly (bypassing lock)
        with pytest.raises(TicketsUnavailableError):
            order_service._book_tickets_with_lock(
                user_id=user_id,
                event_id=event_id,
                ticket_ids=ticket_ids,
            )

    @pytest.mark.asyncio
    async def test_booking_nonexistent_event_raises_error(self):
        """
        **Feature: infrastructure-setup, Property 17: No Overselling (Concurrency Safety)**
        **Validates: Requirements 17.5, 17.7**

        For any booking attempt with non-existent event,
        EventNotFoundError SHALL be raised.
        """
        # Setup
        event_id = str(uuid4())
        user_id = str(uuid4())
        ticket_ids = [str(uuid4())]

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return None (event not found)
        mock_db.get = MagicMock(return_value=None)

        # Create order service
        order_service = OrderService(mock_db)

        # Test the internal method directly (bypassing lock)
        with pytest.raises(EventNotFoundError):
            order_service._book_tickets_with_lock(
                user_id=user_id,
                event_id=event_id,
                ticket_ids=ticket_ids,
            )


# ============================================================================
# Property 19: Order Total Calculation
# ============================================================================


class TestOrderTotalCalculation:
    """
    **Feature: infrastructure-setup, Property 19: Order Total Calculation**
    **Validates: Requirements 18.4**

    For any order with N tickets at price P each, the order's total_amount
    SHALL equal N × P.
    """

    @given(
        tickets_count=valid_booking_count_strategy,
        price=valid_price_strategy,
    )
    @pytest.mark.asyncio
    async def test_order_total_equals_tickets_times_price(
        self,
        tickets_count: int,
        price: Decimal,
    ):
        """
        **Feature: infrastructure-setup, Property 19: Order Total Calculation**
        **Validates: Requirements 18.4**

        For any order with N tickets at price P, total_amount SHALL equal N × P.
        """
        # Setup
        event_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock event with specific price
        event = create_mock_event(
            event_id=event_id,
            total_tickets=100,
            available_tickets=100,
            price=price,
        )

        # Create mock tickets
        tickets = create_mock_tickets(event_id, tickets_count)
        ticket_ids = [t.id for t in tickets]

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return event
        def mock_get(model, id):
            if model == Event and id == event_id:
                return event
            return None

        mock_db.get = MagicMock(side_effect=mock_get)

        # Mock execute for SELECT FOR UPDATE query
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = tickets
        mock_execute_result = MagicMock()
        mock_execute_result.scalars.return_value = mock_scalars
        mock_db.execute = MagicMock(return_value=mock_execute_result)

        # Track added objects
        added_objects = []
        mock_db.add = MagicMock(side_effect=lambda obj: added_objects.append(obj))
        mock_db.commit = MagicMock()
        mock_db.refresh = MagicMock()

        # Create order service
        order_service = OrderService(mock_db)

        # Mock the event_lock context manager
        with patch("app.services.order_service.event_lock") as mock_lock:
            mock_lock.return_value.__aenter__ = AsyncMock()
            mock_lock.return_value.__aexit__ = AsyncMock()

            # Execute booking
            order = await order_service.book_tickets(
                user_id=user_id,
                event_id=event_id,
                ticket_ids=ticket_ids,
            )

        # Verify total_amount = N × P
        expected_total = price * tickets_count
        assert order.total_amount == expected_total


# ============================================================================
# Property 20: Order Cancellation Returns Tickets
# ============================================================================


class TestOrderCancellationReturnsTickets:
    """
    **Feature: infrastructure-setup, Property 20: Order Cancellation Returns Tickets**
    **Validates: Requirements 18.3**

    For any order cancellation within 15 minutes, all associated tickets
    SHALL return to AVAILABLE status.
    """

    @given(tickets_count=valid_booking_count_strategy)
    @pytest.mark.asyncio
    async def test_cancellation_returns_tickets_to_available(
        self,
        tickets_count: int,
    ):
        """
        **Feature: infrastructure-setup, Property 20: Order Cancellation Returns Tickets**
        **Validates: Requirements 18.3**

        For any order cancellation within 15 minutes, all tickets SHALL
        return to AVAILABLE status.
        """
        # Setup
        event_id = str(uuid4())
        order_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock event
        event = create_mock_event(
            event_id=event_id,
            total_tickets=100,
            available_tickets=100 - tickets_count,  # Some tickets booked
            price=Decimal("50.00"),
        )
        initial_available = event.available_tickets

        # Create mock tickets (BOOKED status)
        tickets = create_mock_tickets(event_id, tickets_count, status=TicketStatus.BOOKED)

        # Create mock order (created just now, within 15-minute window)
        order = create_mock_order(
            order_id=order_id,
            user_id=user_id,
            total_amount=Decimal("50.00") * tickets_count,
            status=OrderStatus.PENDING,
            created_at=datetime.utcnow(),  # Just created
        )

        # Create order items
        order_items = []
        for ticket in tickets:
            item = OrderItem(
                id=str(uuid4()),
                order_id=order_id,
                ticket_id=ticket.id,
            )
            order_items.append(item)
        order.items = order_items

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return order, tickets, and event
        def mock_get(model, id):
            if model == Order and id == order_id:
                return order
            if model == Event and id == event_id:
                return event
            for ticket in tickets:
                if model == Ticket and id == ticket.id:
                    return ticket
            return None

        mock_db.get = MagicMock(side_effect=mock_get)
        mock_db.commit = MagicMock()
        mock_db.refresh = MagicMock()

        # Create order service
        order_service = OrderService(mock_db)

        # Execute cancellation
        cancelled_order = await order_service.cancel_order(
            order_id=order_id,
            user_id=user_id,
        )

        # Verify order status is CANCELLED
        assert cancelled_order.status == OrderStatus.CANCELLED

        # Verify all tickets returned to AVAILABLE status
        for ticket in tickets:
            assert ticket.status == TicketStatus.AVAILABLE

        # Verify available_tickets increased by tickets_count
        assert event.available_tickets == initial_available + tickets_count

    @given(tickets_count=valid_booking_count_strategy)
    @pytest.mark.asyncio
    async def test_cancellation_after_window_raises_error(
        self,
        tickets_count: int,
    ):
        """
        **Feature: infrastructure-setup, Property 20: Order Cancellation Returns Tickets**
        **Validates: Requirements 18.3**

        For any order cancellation after 15 minutes, OrderCancellationError
        SHALL be raised.
        """
        # Setup
        event_id = str(uuid4())
        order_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock order (created 20 minutes ago, outside 15-minute window)
        order = create_mock_order(
            order_id=order_id,
            user_id=user_id,
            total_amount=Decimal("50.00") * tickets_count,
            status=OrderStatus.PENDING,
            created_at=datetime.utcnow() - timedelta(minutes=20),  # 20 minutes ago
        )

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return order
        mock_db.get = MagicMock(return_value=order)

        # Create order service
        order_service = OrderService(mock_db)

        # Cancellation should raise OrderCancellationError
        with pytest.raises(OrderCancellationError) as exc_info:
            await order_service.cancel_order(
                order_id=order_id,
                user_id=user_id,
            )

        assert "window" in str(exc_info.value).lower() or "expired" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_cancellation_of_paid_order_raises_error(self):
        """
        **Feature: infrastructure-setup, Property 20: Order Cancellation Returns Tickets**
        **Validates: Requirements 18.3**

        For any order with PAID status, cancellation SHALL raise
        OrderCancellationError.
        """
        # Setup
        order_id = str(uuid4())
        user_id = str(uuid4())

        # Create mock order with PAID status
        order = create_mock_order(
            order_id=order_id,
            user_id=user_id,
            total_amount=Decimal("100.00"),
            status=OrderStatus.PAID,  # Already paid
            created_at=datetime.utcnow(),
        )

        # Create mock database session
        mock_db = MagicMock()

        # Mock db.get to return order
        mock_db.get = MagicMock(return_value=order)

        # Create order service
        order_service = OrderService(mock_db)

        # Cancellation should raise OrderCancellationError
        with pytest.raises(OrderCancellationError):
            await order_service.cancel_order(
                order_id=order_id,
                user_id=user_id,
            )
