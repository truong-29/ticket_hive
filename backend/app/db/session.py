"""
TicketHive - Database Session Management

Provides SQLAlchemy engine and session factory for CockroachDB.
Implements connection pooling and retry logic for reliability.
"""

import logging
import time
from typing import Generator, Optional

from sqlalchemy import create_engine, text, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)

# Database connection constants
MAX_RETRIES = 3
RETRY_INTERVAL_SECONDS = 5

# Global engine and session factory
engine: Optional[Engine] = None
SessionLocal: Optional[sessionmaker] = None


def create_db_engine_with_retry() -> Engine:
    """
    Create SQLAlchemy engine with retry logic.

    Attempts to connect to the database up to MAX_RETRIES times,
    waiting RETRY_INTERVAL_SECONDS between attempts.

    Returns:
        SQLAlchemy Engine instance.

    Raises:
        OperationalError: If all connection attempts fail.
    """
    last_exception = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"Attempting database connection (attempt {attempt}/{MAX_RETRIES})...")

            db_engine = create_engine(
                settings.database_url_sync,
                pool_size=settings.DB_POOL_SIZE,
                max_overflow=settings.DB_MAX_OVERFLOW,
                pool_pre_ping=True,  # Verify connection before use
                pool_recycle=3600,  # Recycle connections after 1 hour
                # Disable insertmanyvalues for CockroachDB UUID compatibility
                # This fixes sentinel value matching issues with UUID primary keys
                use_insertmanyvalues=False,
                connect_args={
                    "connect_timeout": 10,  # Connection timeout in seconds
                },
            )

            # Test the connection
            with db_engine.connect() as conn:
                conn.execute(text("SELECT 1"))

            logger.info("Database connection established successfully.")
            return db_engine

        except OperationalError as e:
            last_exception = e
            logger.warning(f"Database connection attempt {attempt}/{MAX_RETRIES} failed: {e}")

            if attempt < MAX_RETRIES:
                logger.info(f"Retrying in {RETRY_INTERVAL_SECONDS} seconds...")
                time.sleep(RETRY_INTERVAL_SECONDS)

    logger.error(f"Failed to connect to database after {MAX_RETRIES} attempts.")
    raise last_exception or OperationalError("Failed to connect to database")


def init_db() -> None:
    """
    Initialize database engine and session factory.

    Creates the SQLAlchemy engine with connection pooling and
    configures the session factory.
    """
    global engine, SessionLocal

    if engine is not None:
        logger.debug("Database already initialized, skipping.")
        return

    engine = create_db_engine_with_retry()

    SessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    # Register event listeners for connection pool monitoring
    @event.listens_for(engine, "connect")
    def on_connect(dbapi_conn, connection_record):
        logger.debug("New database connection established from pool.")

    @event.listens_for(engine, "checkout")
    def on_checkout(dbapi_conn, connection_record, connection_proxy):
        logger.debug("Connection checked out from pool.")

    @event.listens_for(engine, "checkin")
    def on_checkin(dbapi_conn, connection_record):
        logger.debug("Connection returned to pool.")


def get_engine() -> Engine:
    """
    Get the SQLAlchemy engine instance.

    Initializes the database if not already done.

    Returns:
        SQLAlchemy Engine instance.
    """
    global engine  # noqa: F824

    if engine is None:
        init_db()

    return engine


def get_db() -> Generator[Session, None, None]:
    """
    Dependency to get database session.

    Creates a new session for each request and ensures
    proper cleanup after the request is complete.

    Yields:
        SQLAlchemy Session instance.
    """
    if SessionLocal is None:
        init_db()

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def check_db_connection() -> bool:
    """
    Check if database connection is healthy.

    Performs a simple query to verify the database is accessible.

    Returns:
        True if connection is successful, False otherwise.
    """
    try:
        db_engine = get_engine()

        with db_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False


def close_db() -> None:
    """
    Close database connections and dispose of the engine.

    Should be called during application shutdown.
    """
    global engine, SessionLocal

    if engine is not None:
        engine.dispose()
        engine = None
        SessionLocal = None
        logger.info("Database connections closed.")
