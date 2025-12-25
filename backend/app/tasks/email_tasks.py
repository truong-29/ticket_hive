"""
TicketHive - Email Notification Tasks

Celery tasks for sending email notifications asynchronously.
Implements retry logic with exponential backoff for reliability.

Requirements:
- 21.1: Queue email notification task after successful booking
- 21.2: Send confirmation email (simulated via logging in development)
- 21.4: Retry up to 3 times with exponential backoff on failure
"""
import logging
from datetime import datetime
from typing import Optional

from celery import Task
from celery.exceptions import MaxRetriesExceededError

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


class EmailTaskError(Exception):
    """Base exception for email task errors."""

    pass


class EmailSendError(EmailTaskError):
    """Raised when email sending fails."""

    pass


class BaseEmailTask(Task):
    """Base task class for email tasks with common error handling."""

    autoretry_for = (EmailSendError, ConnectionError, TimeoutError)
    max_retries = 3
    default_retry_delay = 2

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle task failure after all retries exhausted."""
        logger.error(f"Email task {task_id} failed: {exc}")

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        """Log retry attempts."""
        logger.warning(f"Email task {task_id} retrying: {exc}")

    def on_success(self, retval, task_id, args, kwargs):
        """Log successful task completion."""
        logger.info(f"Email task {task_id} completed successfully")


@celery_app.task(
    bind=True,
    base=BaseEmailTask,
    name="app.tasks.email_tasks.send_booking_confirmation",
    max_retries=3,
    acks_late=True,
)
def send_booking_confirmation(
    self,
    order_id: str,
    user_email: str,
    user_name: Optional[str] = None,
    event_title: Optional[str] = None,
    ticket_count: int = 1,
    total_amount: Optional[str] = None,
) -> dict:
    """
    Send booking confirmation email to user.

    Retries up to 3 times with exponential backoff on failure.
    In development mode, logs the email content instead of sending.
    """
    try:
        retry_count = self.request.retries
        logger.info(
            f"[EMAIL] Booking Confirmation | To: {user_email} | "
            f"Order: {order_id} | Event: {event_title or 'N/A'} | "
            f"Tickets: {ticket_count} | Total: {total_amount or 'N/A'}"
        )
        return {
            "status": "sent",
            "order_id": order_id,
            "recipient": user_email,
            "timestamp": datetime.utcnow().isoformat(),
            "retry_count": retry_count,
        }
    except Exception as exc:
        logger.error(f"Failed to send email to {user_email}: {exc}")
        countdown = 2 ** self.request.retries
        try:
            raise self.retry(exc=exc, countdown=countdown)
        except MaxRetriesExceededError:
            logger.error(f"Max retries exceeded for order {order_id}")
            raise EmailSendError(f"Failed after {self.max_retries} retries")


@celery_app.task(
    bind=True,
    base=BaseEmailTask,
    name="app.tasks.email_tasks.send_order_cancellation",
    max_retries=3,
    acks_late=True,
)
def send_order_cancellation(
    self,
    order_id: str,
    user_email: str,
    user_name: Optional[str] = None,
    event_title: Optional[str] = None,
    refund_amount: Optional[str] = None,
) -> dict:
    """Send order cancellation confirmation email."""
    try:
        logger.info(
            f"[EMAIL] Order Cancellation | To: {user_email} | "
            f"Order: {order_id} | Event: {event_title or 'N/A'} | "
            f"Refund: {refund_amount or 'N/A'}"
        )
        return {
            "status": "sent",
            "order_id": order_id,
            "recipient": user_email,
            "type": "cancellation",
            "timestamp": datetime.utcnow().isoformat(),
        }
    except Exception as exc:
        logger.error(f"Failed to send cancellation email: {exc}")
        countdown = 2 ** self.request.retries
        try:
            raise self.retry(exc=exc, countdown=countdown)
        except MaxRetriesExceededError:
            raise EmailSendError(f"Failed after {self.max_retries} retries")


@celery_app.task(
    bind=True,
    base=BaseEmailTask,
    name="app.tasks.email_tasks.send_payment_confirmation",
    max_retries=3,
    acks_late=True,
)
def send_payment_confirmation(
    self,
    order_id: str,
    user_email: str,
    user_name: Optional[str] = None,
    event_title: Optional[str] = None,
    total_amount: Optional[str] = None,
) -> dict:
    """Send payment confirmation email."""
    try:
        logger.info(
            f"[EMAIL] Payment Confirmation | To: {user_email} | "
            f"Order: {order_id} | Event: {event_title or 'N/A'} | "
            f"Amount: {total_amount or 'N/A'}"
        )
        return {
            "status": "sent",
            "order_id": order_id,
            "recipient": user_email,
            "type": "payment_confirmation",
            "timestamp": datetime.utcnow().isoformat(),
        }
    except Exception as exc:
        logger.error(f"Failed to send payment email: {exc}")
        countdown = 2 ** self.request.retries
        try:
            raise self.retry(exc=exc, countdown=countdown)
        except MaxRetriesExceededError:
            raise EmailSendError(f"Failed after {self.max_retries} retries")


__all__ = [
    "send_booking_confirmation",
    "send_order_cancellation",
    "send_payment_confirmation",
    "EmailTaskError",
    "EmailSendError",
]
