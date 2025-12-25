"""
TicketHive - Custom Prometheus Metrics

Defines custom metrics for monitoring booking operations and lock acquisition.

Requirements:
- 23.1: Record request_duration_seconds metric with labels (method, endpoint, status)
- 23.2: Increment request_count metric
- 24.1: Request rate graph
- 24.2: Response time percentiles (p50, p95, p99)
- 24.3: Error rate graph
"""

from prometheus_client import Counter, Histogram, Gauge, Info

# =============================================================================
# Booking Metrics
# =============================================================================

# Counter for booking attempts (success/failure)
BOOKING_TOTAL = Counter(
    "tickethive_booking_total",
    "Total number of booking attempts",
    ["status", "event_id"],
)

BOOKING_SUCCESS = Counter(
    "tickethive_booking_success_total",
    "Total number of successful bookings",
    ["event_id"],
)

BOOKING_FAILURE = Counter(
    "tickethive_booking_failure_total",
    "Total number of failed bookings",
    ["event_id", "reason"],
)

# Histogram for booking duration
BOOKING_DURATION = Histogram(
    "tickethive_booking_duration_seconds",
    "Time spent processing a booking request",
    ["event_id"],
    buckets=(0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0),
)

# Gauge for tickets booked per booking
TICKETS_PER_BOOKING = Histogram(
    "tickethive_tickets_per_booking",
    "Number of tickets per booking",
    buckets=(1, 2, 3, 4, 5, 10, 20, 50, 100),
)

# =============================================================================
# Lock Metrics
# =============================================================================

# Histogram for lock acquisition time
LOCK_ACQUISITION_TIME = Histogram(
    "tickethive_lock_acquisition_seconds",
    "Time spent acquiring distributed lock",
    ["resource_type"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

# Counter for lock acquisition attempts
LOCK_ACQUISITION_TOTAL = Counter(
    "tickethive_lock_acquisition_total",
    "Total number of lock acquisition attempts",
    ["resource_type", "status"],
)

# Gauge for currently held locks
LOCKS_HELD = Gauge(
    "tickethive_locks_held",
    "Number of currently held locks",
    ["resource_type"],
)

# Counter for lock timeouts
LOCK_TIMEOUT_TOTAL = Counter(
    "tickethive_lock_timeout_total",
    "Total number of lock acquisition timeouts",
    ["resource_type"],
)

# =============================================================================
# Order Metrics
# =============================================================================

# Counter for order status changes
ORDER_STATUS_CHANGES = Counter(
    "tickethive_order_status_changes_total",
    "Total number of order status changes",
    ["from_status", "to_status"],
)

# Counter for order cancellations
ORDER_CANCELLATION_TOTAL = Counter(
    "tickethive_order_cancellation_total",
    "Total number of order cancellations",
    ["reason"],
)

# Histogram for order total amount
ORDER_AMOUNT = Histogram(
    "tickethive_order_amount",
    "Order total amount distribution",
    buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000),
)

# =============================================================================
# Event Metrics
# =============================================================================

# Gauge for available tickets per event
EVENT_AVAILABLE_TICKETS = Gauge(
    "tickethive_event_available_tickets",
    "Number of available tickets per event",
    ["event_id", "event_title"],
)

# Counter for event cache hits/misses
EVENT_CACHE_OPERATIONS = Counter(
    "tickethive_event_cache_operations_total",
    "Total number of event cache operations",
    ["operation"],  # hit, miss, invalidate
)

# =============================================================================
# Authentication Metrics
# =============================================================================

# Counter for authentication attempts
AUTH_ATTEMPTS = Counter(
    "tickethive_auth_attempts_total",
    "Total number of authentication attempts",
    ["type", "status"],  # type: login, register, refresh; status: success, failure
)

# Counter for rate limit hits
RATE_LIMIT_HITS = Counter(
    "tickethive_rate_limit_hits_total",
    "Total number of rate limit hits",
    ["endpoint"],
)

# =============================================================================
# System Metrics
# =============================================================================

# Info metric for application version
APP_INFO = Info(
    "tickethive_app",
    "Application information",
)

# Gauge for database connection pool
DB_POOL_SIZE = Gauge(
    "tickethive_db_pool_size",
    "Database connection pool size",
    ["pool_type"],  # active, idle, overflow
)

# Gauge for Redis connection status
REDIS_CONNECTION_STATUS = Gauge(
    "tickethive_redis_connection_status",
    "Redis connection status (1=connected, 0=disconnected)",
)


# =============================================================================
# Helper Functions
# =============================================================================


def record_booking_success(event_id: str, ticket_count: int, duration: float):
    """
    Record a successful booking.

    Args:
        event_id: The event ID
        ticket_count: Number of tickets booked
        duration: Time taken for booking in seconds
    """
    BOOKING_TOTAL.labels(status="success", event_id=event_id).inc()
    BOOKING_SUCCESS.labels(event_id=event_id).inc()
    BOOKING_DURATION.labels(event_id=event_id).observe(duration)
    TICKETS_PER_BOOKING.observe(ticket_count)


def record_booking_failure(event_id: str, reason: str, duration: float = None):
    """
    Record a failed booking.

    Args:
        event_id: The event ID
        reason: Reason for failure (e.g., "tickets_unavailable", "lock_timeout")
        duration: Time taken before failure in seconds (optional)
    """
    BOOKING_TOTAL.labels(status="failure", event_id=event_id).inc()
    BOOKING_FAILURE.labels(event_id=event_id, reason=reason).inc()
    if duration is not None:
        BOOKING_DURATION.labels(event_id=event_id).observe(duration)


def record_lock_acquisition(resource_type: str, success: bool, duration: float):
    """
    Record a lock acquisition attempt.

    Args:
        resource_type: Type of resource being locked (e.g., "event")
        success: Whether lock was acquired
        duration: Time taken to acquire lock in seconds
    """
    status = "success" if success else "failure"
    LOCK_ACQUISITION_TOTAL.labels(resource_type=resource_type, status=status).inc()
    LOCK_ACQUISITION_TIME.labels(resource_type=resource_type).observe(duration)

    if not success:
        LOCK_TIMEOUT_TOTAL.labels(resource_type=resource_type).inc()


def record_lock_held(resource_type: str, delta: int = 1):
    """
    Update the count of currently held locks.

    Args:
        resource_type: Type of resource
        delta: Change in lock count (+1 for acquire, -1 for release)
    """
    if delta > 0:
        LOCKS_HELD.labels(resource_type=resource_type).inc()
    else:
        LOCKS_HELD.labels(resource_type=resource_type).dec()


def record_order_status_change(from_status: str, to_status: str):
    """
    Record an order status change.

    Args:
        from_status: Previous status
        to_status: New status
    """
    ORDER_STATUS_CHANGES.labels(from_status=from_status, to_status=to_status).inc()


def record_order_amount(amount: float):
    """
    Record an order amount.

    Args:
        amount: Order total amount
    """
    ORDER_AMOUNT.observe(amount)


def record_auth_attempt(auth_type: str, success: bool):
    """
    Record an authentication attempt.

    Args:
        auth_type: Type of auth (login, register, refresh)
        success: Whether auth was successful
    """
    status = "success" if success else "failure"
    AUTH_ATTEMPTS.labels(type=auth_type, status=status).inc()


def record_cache_operation(operation: str):
    """
    Record a cache operation.

    Args:
        operation: Type of operation (hit, miss, invalidate)
    """
    EVENT_CACHE_OPERATIONS.labels(operation=operation).inc()


def update_event_tickets(event_id: str, event_title: str, available: int):
    """
    Update the available tickets gauge for an event.

    Args:
        event_id: Event ID
        event_title: Event title
        available: Number of available tickets
    """
    EVENT_AVAILABLE_TICKETS.labels(event_id=event_id, event_title=event_title).set(available)


def set_app_info(version: str, environment: str):
    """
    Set application info metric.

    Args:
        version: Application version
        environment: Environment (dev, staging, prod)
    """
    APP_INFO.info(
        {
            "version": version,
            "environment": environment,
        }
    )
