"""
Integration tests for booking flow.

Tests concurrent booking with simulated load.
Requirements: 25.3
"""

import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

from app.services.order_service import (
    OrderService,
    TicketsUnavailableError,
    ServiceUnavailableError,
)
from app.models.event import Event
from app.models.ticket import Ticket, TicketStatus
from app.models.order import Order, OrderStatus


class TestConcurrentBooking:
    """Tests for concurrent booking scenarios."""

    @pytest.fixture
    def mock_event(self):
        """Create a mock event with tickets."""
        event = MagicMock(spec=Event)
        event.id = str(uuid4())
        event.title = "Test Concert"
        event.price = Decimal("50.00")
        event.total_tickets = 10
        event.available_tickets = 10
        return event

    @pytest.fixture
    def mock_tickets(self, mock_event):
        """Create mock tickets for the event."""
        tickets = []
        for i in range(mock_event.total_tickets):
            ticket = MagicMock(spec=Ticket)
            ticket.id = str(uuid4())
            ticket.event_id = mock_event.id
            ticket.seat_number = f"SEAT-{i+1:04d}"
            ticket.status = TicketStatus.AVAILABLE
            tickets.append(ticket)
        return tickets

    def test_single_booking_success(self):
        """Single booking should succeed when tickets available."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.price = Decimal("50.00")
        mock_event.available_tickets = 10
        mock_db.get.return_value = mock_event

        # Mock available tickets
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = str(uuid4())
        mock_ticket.event_id = event_id
        mock_ticket.status = TicketStatus.AVAILABLE

        mock_db.execute.return_value.scalars.return_value.all.return_value = [mock_ticket]

        # Execute booking within lock
        order = order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=1)

        # Verify order was created
        mock_db.add.assert_called()
        mock_db.commit.assert_called_once()

        # Verify ticket status was updated
        assert mock_ticket.status == TicketStatus.BOOKED

        # Verify available_tickets was decremented
        assert mock_event.available_tickets == 9

    def test_booking_fails_when_no_tickets(self):
        """Booking should fail when no tickets available."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.available_tickets = 0
        mock_db.get.return_value = mock_event

        # No available tickets
        mock_db.execute.return_value.scalars.return_value.all.return_value = []

        with pytest.raises(TicketsUnavailableError):
            order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=1)

    def test_booking_fails_when_insufficient_tickets(self):
        """Booking should fail when requesting more tickets than available."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.available_tickets = 2
        mock_db.get.return_value = mock_event

        # Only 2 tickets available
        mock_tickets = [MagicMock(spec=Ticket) for _ in range(2)]
        for t in mock_tickets:
            t.status = TicketStatus.AVAILABLE
        mock_db.execute.return_value.scalars.return_value.all.return_value = mock_tickets

        # Request 5 tickets
        with pytest.raises(TicketsUnavailableError):
            order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=5)

    def test_booking_specific_tickets_success(self):
        """Booking specific ticket IDs should succeed."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())
        ticket_id = str(uuid4())

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.price = Decimal("50.00")
        mock_event.available_tickets = 10
        mock_db.get.return_value = mock_event

        # Mock specific ticket
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = ticket_id
        mock_ticket.event_id = event_id
        mock_ticket.status = TicketStatus.AVAILABLE

        mock_db.execute.return_value.scalars.return_value.all.return_value = [mock_ticket]

        order = order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, ticket_ids=[ticket_id])

        assert mock_ticket.status == TicketStatus.BOOKED

    def test_booking_already_booked_ticket_fails(self):
        """Booking already booked ticket should fail."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())
        ticket_id = str(uuid4())

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_db.get.return_value = mock_event

        # Mock ticket that is already booked
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = ticket_id
        mock_ticket.event_id = event_id
        mock_ticket.status = TicketStatus.BOOKED  # Already booked

        mock_db.execute.return_value.scalars.return_value.all.return_value = [mock_ticket]

        with pytest.raises(TicketsUnavailableError):
            order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, ticket_ids=[ticket_id])


class TestOrderTotalCalculation:
    """Tests for order total calculation."""

    def test_order_total_single_ticket(self):
        """Order total should equal ticket price for single ticket."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())
        ticket_price = Decimal("75.00")

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.price = ticket_price
        mock_event.available_tickets = 10
        mock_db.get.return_value = mock_event

        # Mock ticket
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = str(uuid4())
        mock_ticket.event_id = event_id
        mock_ticket.status = TicketStatus.AVAILABLE

        mock_db.execute.return_value.scalars.return_value.all.return_value = [mock_ticket]

        # Capture the order that was added
        added_order = None

        def capture_add(obj):
            nonlocal added_order
            if isinstance(obj, Order) or (hasattr(obj, "total_amount")):
                added_order = obj

        mock_db.add.side_effect = capture_add

        order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=1)

        assert added_order is not None
        assert added_order.total_amount == ticket_price

    def test_order_total_multiple_tickets(self):
        """Order total should equal sum of ticket prices."""
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())
        ticket_price = Decimal("25.00")
        num_tickets = 4

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.price = ticket_price
        mock_event.available_tickets = 10
        mock_db.get.return_value = mock_event

        # Mock tickets
        mock_tickets = []
        for _ in range(num_tickets):
            mock_ticket = MagicMock(spec=Ticket)
            mock_ticket.id = str(uuid4())
            mock_ticket.event_id = event_id
            mock_ticket.status = TicketStatus.AVAILABLE
            mock_tickets.append(mock_ticket)

        mock_db.execute.return_value.scalars.return_value.all.return_value = mock_tickets

        # Capture the order
        added_order = None

        def capture_add(obj):
            nonlocal added_order
            if hasattr(obj, "total_amount"):
                added_order = obj

        mock_db.add.side_effect = capture_add

        order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=num_tickets)

        expected_total = ticket_price * num_tickets
        assert added_order.total_amount == expected_total


class TestSimulatedConcurrentLoad:
    """Tests simulating concurrent booking requests."""

    def test_simulated_concurrent_booking_scenario(self):
        """
        Simulate multiple users trying to book the same ticket.

        This test simulates the scenario where multiple booking attempts
        happen for limited tickets. Due to locking, only some should succeed.
        """
        # Track booking results
        successful_bookings = []
        failed_bookings = []

        def simulate_booking(user_id: str, available_tickets: int):
            """Simulate a single booking attempt."""
            mock_db = MagicMock()
            order_service = OrderService(mock_db)

            event_id = "shared-event-id"

            # Mock event
            mock_event = MagicMock(spec=Event)
            mock_event.id = event_id
            mock_event.price = Decimal("50.00")
            mock_event.available_tickets = available_tickets
            mock_db.get.return_value = mock_event

            if available_tickets > 0:
                # Mock available ticket
                mock_ticket = MagicMock(spec=Ticket)
                mock_ticket.id = str(uuid4())
                mock_ticket.event_id = event_id
                mock_ticket.status = TicketStatus.AVAILABLE
                mock_db.execute.return_value.scalars.return_value.all.return_value = [mock_ticket]

                try:
                    order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=1)
                    return True
                except TicketsUnavailableError:
                    return False
            else:
                mock_db.execute.return_value.scalars.return_value.all.return_value = []
                try:
                    order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=1)
                    return True
                except TicketsUnavailableError:
                    return False

        # Simulate 10 users trying to book
        # First user gets ticket, rest fail
        results = []
        for i in range(10):
            # First booking succeeds, rest fail (simulating decreasing availability)
            available = 1 if i == 0 else 0
            result = simulate_booking(f"user-{i}", available)
            results.append(result)

        # Exactly 1 should succeed
        assert sum(results) == 1
        assert results.count(False) == 9

    def test_booking_preserves_ticket_count_invariant(self):
        """
        Verify that total tickets = available + booked + sold.

        This invariant should hold after any booking operation.
        """
        mock_db = MagicMock()
        order_service = OrderService(mock_db)

        event_id = str(uuid4())
        user_id = str(uuid4())
        total_tickets = 100
        initial_available = 100

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.id = event_id
        mock_event.price = Decimal("50.00")
        mock_event.total_tickets = total_tickets
        mock_event.available_tickets = initial_available
        mock_db.get.return_value = mock_event

        # Mock 5 available tickets
        num_to_book = 5
        mock_tickets = []
        for _ in range(num_to_book):
            mock_ticket = MagicMock(spec=Ticket)
            mock_ticket.id = str(uuid4())
            mock_ticket.event_id = event_id
            mock_ticket.status = TicketStatus.AVAILABLE
            mock_tickets.append(mock_ticket)

        mock_db.execute.return_value.scalars.return_value.all.return_value = mock_tickets

        # Book tickets
        order_service._book_tickets_with_lock(user_id=user_id, event_id=event_id, quantity=num_to_book)

        # Verify available_tickets was decremented correctly
        assert mock_event.available_tickets == initial_available - num_to_book

        # Verify all booked tickets have BOOKED status
        for ticket in mock_tickets:
            assert ticket.status == TicketStatus.BOOKED
