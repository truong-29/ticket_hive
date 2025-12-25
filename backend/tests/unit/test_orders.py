"""
Unit tests for order module.

Tests order management operations.
Requirements: 25.2
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from app.services.order_service import (
    OrderService,
    OrderNotFoundError,
    OrderCancellationError,
    OrderPaymentError,
    TicketsUnavailableError,
)
from app.models.order import Order, OrderItem, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.models.event import Event


class TestOrderCancellation:
    """Tests for order cancellation."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def order_service(self, mock_db):
        """Create OrderService instance with mock db."""
        return OrderService(mock_db)

    @pytest.mark.asyncio
    async def test_cancel_order_success(self, order_service, mock_db):
        """Order cancellation should succeed within time window."""
        order_id = str(uuid4())
        user_id = str(uuid4())
        event_id = str(uuid4())

        # Mock order within cancellation window
        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id
        mock_order.status = OrderStatus.PENDING
        mock_order.created_at = datetime.utcnow() - timedelta(minutes=5)  # 5 mins ago
        mock_order.total_amount = Decimal("100.00")

        # Mock ticket
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = str(uuid4())
        mock_ticket.event_id = event_id
        mock_ticket.status = TicketStatus.BOOKED

        # Mock order item
        mock_item = MagicMock(spec=OrderItem)
        mock_item.ticket_id = mock_ticket.id
        mock_order.items = [mock_item]

        # Mock event
        mock_event = MagicMock(spec=Event)
        mock_event.available_tickets = 5

        def mock_get(model, id):
            if model == Order:
                return mock_order
            elif model == Ticket:
                return mock_ticket
            elif model == Event:
                return mock_event
            return None

        mock_db.get.side_effect = mock_get

        with patch.object(order_service, "_queue_cancellation_email"):
            result = await order_service.cancel_order(order_id, user_id)

        assert mock_order.status == OrderStatus.CANCELLED
        assert mock_ticket.status == TicketStatus.AVAILABLE
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_cancel_order_expired_window(self, order_service, mock_db):
        """Order cancellation should fail after time window."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        # Mock order outside cancellation window
        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id
        mock_order.status = OrderStatus.PENDING
        mock_order.created_at = datetime.utcnow() - timedelta(minutes=20)  # 20 mins ago

        mock_db.get.return_value = mock_order

        with pytest.raises(OrderCancellationError):
            await order_service.cancel_order(order_id, user_id)

    @pytest.mark.asyncio
    async def test_cancel_order_wrong_status(self, order_service, mock_db):
        """Order cancellation should fail for non-PENDING orders."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id
        mock_order.status = OrderStatus.PAID  # Already paid

        mock_db.get.return_value = mock_order

        with pytest.raises(OrderCancellationError):
            await order_service.cancel_order(order_id, user_id)

    @pytest.mark.asyncio
    async def test_cancel_order_not_found(self, order_service, mock_db):
        """Order cancellation should fail for non-existent order."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_db.get.return_value = None

        with pytest.raises(OrderNotFoundError):
            await order_service.cancel_order(order_id, user_id)

    @pytest.mark.asyncio
    async def test_cancel_order_wrong_user(self, order_service, mock_db):
        """Order cancellation should fail for different user."""
        order_id = str(uuid4())
        user_id = str(uuid4())
        other_user_id = str(uuid4())

        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = other_user_id  # Different user

        mock_db.get.return_value = mock_order

        with pytest.raises(OrderNotFoundError):
            await order_service.cancel_order(order_id, user_id)


class TestOrderPayment:
    """Tests for order payment confirmation."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def order_service(self, mock_db):
        """Create OrderService instance with mock db."""
        return OrderService(mock_db)

    @pytest.mark.asyncio
    async def test_confirm_payment_success(self, order_service, mock_db):
        """Payment confirmation should update order and ticket status."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        # Mock order
        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id
        mock_order.status = OrderStatus.PENDING
        mock_order.total_amount = Decimal("100.00")

        # Mock ticket
        mock_ticket = MagicMock(spec=Ticket)
        mock_ticket.id = str(uuid4())
        mock_ticket.status = TicketStatus.BOOKED
        mock_ticket.event_id = str(uuid4())

        # Mock order item
        mock_item = MagicMock(spec=OrderItem)
        mock_item.ticket_id = mock_ticket.id
        mock_item.ticket = mock_ticket
        mock_order.items = [mock_item]

        def mock_get(model, id):
            if model == Order:
                return mock_order
            elif model == Ticket:
                return mock_ticket
            return None

        mock_db.get.side_effect = mock_get

        with patch.object(order_service, "_queue_payment_confirmation_email"):
            result = await order_service.confirm_payment(order_id, user_id)

        assert mock_order.status == OrderStatus.PAID
        assert mock_ticket.status == TicketStatus.SOLD
        mock_db.commit.assert_called_once()

    @pytest.mark.asyncio
    async def test_confirm_payment_wrong_status(self, order_service, mock_db):
        """Payment confirmation should fail for non-PENDING orders."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id
        mock_order.status = OrderStatus.CANCELLED  # Already cancelled

        mock_db.get.return_value = mock_order

        with pytest.raises(OrderPaymentError):
            await order_service.confirm_payment(order_id, user_id)

    @pytest.mark.asyncio
    async def test_confirm_payment_not_found(self, order_service, mock_db):
        """Payment confirmation should fail for non-existent order."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_db.get.return_value = None

        with pytest.raises(OrderNotFoundError):
            await order_service.confirm_payment(order_id, user_id)


class TestOrderRetrieval:
    """Tests for order retrieval operations."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def order_service(self, mock_db):
        """Create OrderService instance with mock db."""
        return OrderService(mock_db)

    @pytest.mark.asyncio
    async def test_get_order_success(self, order_service, mock_db):
        """Get order should return order for correct user."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = user_id

        mock_db.get.return_value = mock_order

        result = await order_service.get_order(order_id, user_id)

        assert result == mock_order

    @pytest.mark.asyncio
    async def test_get_order_not_found(self, order_service, mock_db):
        """Get order should fail for non-existent order."""
        order_id = str(uuid4())
        user_id = str(uuid4())

        mock_db.get.return_value = None

        with pytest.raises(OrderNotFoundError):
            await order_service.get_order(order_id, user_id)

    @pytest.mark.asyncio
    async def test_get_order_wrong_user(self, order_service, mock_db):
        """Get order should fail for different user."""
        order_id = str(uuid4())
        user_id = str(uuid4())
        other_user_id = str(uuid4())

        mock_order = MagicMock(spec=Order)
        mock_order.id = order_id
        mock_order.user_id = other_user_id

        mock_db.get.return_value = mock_order

        with pytest.raises(OrderNotFoundError):
            await order_service.get_order(order_id, user_id)

    @pytest.mark.asyncio
    async def test_list_user_orders(self, order_service, mock_db):
        """List orders should return paginated results."""
        user_id = str(uuid4())

        # Mock orders
        mock_orders = [MagicMock(spec=Order) for _ in range(3)]

        mock_db.execute.return_value.scalar.return_value = 3
        mock_db.execute.return_value.scalars.return_value.all.return_value = mock_orders

        orders, total = await order_service.list_user_orders(user_id, page=1, size=10)

        assert total == 3
        assert len(orders) == 3
