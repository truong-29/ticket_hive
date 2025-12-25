"""
TicketHive - Order API Endpoints

Provides order management endpoints for ticket booking, order listing,
and order cancellation with concurrency handling.

Requirements: 17.1, 17.2, 17.5, 18.1, 18.2, 18.3
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.schemas.order_schema import (
    BookingRequest,
    OrderResponse,
    OrderDetailResponse,
    OrderListResponse,
    OrderItemResponse,
    OrderItemWithTicketResponse,
)
from app.services.order_service import (
    OrderService,
    TicketsUnavailableError,
    EventNotFoundError,
    OrderNotFoundError,
    OrderCancellationError,
    OrderPaymentError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post(
    "/book",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Book tickets",
    description="Book tickets for an event with concurrency handling.",
)
async def book_tickets(
    booking_request: BookingRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> OrderResponse:
    """
    Book tickets for an event.

    - **event_id**: Event UUID to book tickets for
    - **ticket_ids**: List of ticket UUIDs to book (optional)
    - **quantity**: Number of tickets to book (alternative to ticket_ids)

    Uses distributed locking and database transactions to ensure
    safe concurrent booking. Only one request can succeed when
    multiple users attempt to book the same ticket.

    Requirements: 17.1, 17.2, 17.5, 18.1
    """
    order_service = OrderService(db)

    try:
        logger.info(f"User {current_user.id} booking tickets for event {booking_request.event_id}")
        order = await order_service.book_tickets(
            user_id=str(current_user.id),
            event_id=booking_request.event_id,
            ticket_ids=booking_request.ticket_ids,
            quantity=booking_request.quantity,
        )

        # Convert order items to response format
        items = [
            OrderItemResponse(
                id=str(item.id),
                order_id=str(item.order_id),
                ticket_id=str(item.ticket_id),
                created_at=item.created_at,
            )
            for item in order.items
        ]

        return OrderResponse(
            id=str(order.id),
            user_id=str(order.user_id),
            total_amount=order.total_amount,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=items,
        )

    except ServiceUnavailableError:
        # Lock acquisition failed - HTTP 503
        # Requirements: 17.2
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable, please retry",
        )
    except EventNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id {booking_request.event_id} not found",
        )
    except TicketsUnavailableError:
        # Tickets no longer available - HTTP 409
        # Requirements: 17.5
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tickets no longer available",
        )


@router.get(
    "",
    response_model=OrderListResponse,
    summary="List user orders",
    description="Get paginated list of current user's orders.",
)
async def list_orders(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    size: int = Query(10, ge=1, le=100, description="Items per page"),
) -> OrderListResponse:
    """
    List current user's orders with pagination.

    - **page**: Page number (default: 1)
    - **size**: Number of items per page (default: 10, max: 100)

    Returns paginated list of user's orders sorted by creation date (newest first).

    Requirements: 18.1
    """
    order_service = OrderService(db)

    orders, total = await order_service.list_user_orders(
        user_id=str(current_user.id),
        page=page,
        size=size,
    )

    # Calculate total pages
    pages = (total + size - 1) // size if total > 0 else 0

    # Convert orders to response format
    order_responses = []
    for order in orders:
        items = [
            OrderItemResponse(
                id=str(item.id),
                order_id=str(item.order_id),
                ticket_id=str(item.ticket_id),
                created_at=item.created_at,
            )
            for item in order.items
        ]

        order_responses.append(
            OrderResponse(
                id=str(order.id),
                user_id=str(order.user_id),
                total_amount=order.total_amount,
                status=order.status,
                created_at=order.created_at,
                updated_at=order.updated_at,
                items=items,
            )
        )

    return OrderListResponse(
        items=order_responses,
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/{order_id}",
    response_model=OrderDetailResponse,
    summary="Get order details",
    description="Get details of a specific order by ID.",
)
async def get_order(
    order_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> OrderDetailResponse:
    """
    Get order details by ID.

    - **order_id**: Order UUID

    Returns order details including ticket information.
    Only the order owner can view their orders.

    Requirements: 18.1, 18.2
    """
    order_service = OrderService(db)

    try:
        order = await order_service.get_order(
            order_id=order_id,
            user_id=str(current_user.id),
        )

        # Build detailed response with ticket information
        items = []
        event_title = None
        event_start_time = None

        for item in order.items:
            ticket = item.ticket
            if ticket:
                seat_number = ticket.seat_number
                if ticket.event:
                    event_title = ticket.event.title
                    event_start_time = ticket.event.start_time
            else:
                seat_number = "N/A"

            items.append(
                OrderItemWithTicketResponse(
                    id=str(item.id),
                    order_id=str(item.order_id),
                    ticket_id=str(item.ticket_id),
                    created_at=item.created_at,
                    seat_number=seat_number,
                    event_title=event_title,
                    event_start_time=event_start_time,
                )
            )

        return OrderDetailResponse(
            id=str(order.id),
            user_id=str(order.user_id),
            total_amount=order.total_amount,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=items,
            event_title=event_title,
            event_start_time=event_start_time,
        )

    except OrderNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with id {order_id} not found",
        )


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel order",
    description="Cancel an order within the cancellation window (15 minutes).",
)
async def cancel_order(
    order_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> OrderResponse:
    """
    Cancel an order.

    - **order_id**: Order UUID to cancel

    Order can only be cancelled:
    - Within 15 minutes of creation
    - If status is PENDING

    Cancelled tickets are returned to AVAILABLE status.

    Requirements: 18.3
    """
    order_service = OrderService(db)

    try:
        logger.info(f"User {current_user.id} cancelling order {order_id}")
        order = await order_service.cancel_order(
            order_id=order_id,
            user_id=str(current_user.id),
        )

        # Convert order items to response format
        items = [
            OrderItemResponse(
                id=str(item.id),
                order_id=str(item.order_id),
                ticket_id=str(item.ticket_id),
                created_at=item.created_at,
            )
            for item in order.items
        ]

        return OrderResponse(
            id=str(order.id),
            user_id=str(order.user_id),
            total_amount=order.total_amount,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=items,
        )

    except OrderNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with id {order_id} not found",
        )
    except OrderCancellationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post(
    "/{order_id}/pay",
    response_model=OrderResponse,
    summary="Confirm payment",
    description="Confirm payment for an order.",
)
async def confirm_payment(
    order_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> OrderResponse:
    """
    Confirm payment for an order.

    - **order_id**: Order UUID to confirm payment for

    Updates order status to PAID and ticket status to SOLD.

    Requirements: 18.2
    """
    order_service = OrderService(db)

    try:
        logger.info(f"User {current_user.id} confirming payment for order {order_id}")
        order = await order_service.confirm_payment(
            order_id=order_id,
            user_id=str(current_user.id),
        )

        # Convert order items to response format
        items = [
            OrderItemResponse(
                id=str(item.id),
                order_id=str(item.order_id),
                ticket_id=str(item.ticket_id),
                created_at=item.created_at,
            )
            for item in order.items
        ]

        return OrderResponse(
            id=str(order.id),
            user_id=str(order.user_id),
            total_amount=order.total_amount,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=items,
        )

    except OrderNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with id {order_id} not found",
        )
    except OrderPaymentError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
