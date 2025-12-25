"""
TicketHive - Celery Application Configuration

Configures Celery with RabbitMQ as message broker for asynchronous task processing.
Implements task acknowledgment and retry settings for reliability.
"""

import os
from celery import Celery
from kombu import Exchange, Queue

# Get broker URL from environment or use default
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "amqp://guest:guest@rabbitmq:5672//")

# Create Celery application
celery_app = Celery(
    "tickethive",
    broker=CELERY_BROKER_URL,
    backend="rpc://",  # Use RPC backend for result storage
    include=[
        "app.tasks.email_tasks",  # Email notification tasks
    ],
)

# Celery configuration
celery_app.conf.update(
    # Serialization settings
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    # Timezone
    timezone="UTC",
    enable_utc=True,
    # Task acknowledgment settings (Requirements 20.3)
    # Acknowledge task after completion to ensure reliability
    task_acks_late=True,
    # Reject task if worker is lost (Requirements 20.3)
    task_reject_on_worker_lost=True,
    # Prefetch only one task at a time for fair distribution
    worker_prefetch_multiplier=1,
    # Task result expiration (1 hour)
    result_expires=3600,
    # Retry settings (Requirements 20.4)
    # Default retry policy for all tasks
    task_default_retry_delay=5,  # 5 seconds initial delay
    task_max_retries=3,  # Maximum 3 retries
    # Task time limits
    task_soft_time_limit=25,  # Soft limit: 25 seconds
    task_time_limit=30,  # Hard limit: 30 seconds (Requirements 20.2)
    # Task routing
    task_queues=(
        Queue("default", Exchange("default"), routing_key="default"),
        Queue("email", Exchange("email"), routing_key="email.#"),
    ),
    task_default_queue="default",
    task_default_exchange="default",
    task_default_routing_key="default",
    # Task routes
    task_routes={
        "app.tasks.email_tasks.*": {"queue": "email"},
    },
    # Broker connection retry settings
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=10,
    # Worker settings
    worker_send_task_events=True,
    task_send_sent_event=True,
)


# Optional: Configure beat schedule for periodic tasks (if needed in future)
celery_app.conf.beat_schedule = {
    # Example: Clean up expired orders every hour
    # "cleanup-expired-orders": {
    #     "task": "app.tasks.order_tasks.cleanup_expired_orders",
    #     "schedule": 3600.0,  # Every hour
    # },
}


def get_celery_app() -> Celery:
    """Get the Celery application instance."""
    return celery_app


# Export celery_app for use in other modules
__all__ = ["celery_app", "get_celery_app"]
