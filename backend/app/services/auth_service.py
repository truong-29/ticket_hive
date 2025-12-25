"""
TicketHive - Authentication Service

Provides user registration, login, and token refresh functionality.
"""

import logging
from typing import Optional

from jose import JWTError
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.models.user import User, UserRole
from app.schemas.user_schema import TokenPair, UserCreate

logger = logging.getLogger(__name__)


class AuthServiceError(Exception):
    """Base exception for auth service errors."""

    pass


class EmailAlreadyRegisteredError(AuthServiceError):
    """Raised when attempting to register with an existing email."""

    pass


class InvalidCredentialsError(AuthServiceError):
    """Raised when login credentials are invalid."""

    pass


class InvalidTokenError(AuthServiceError):
    """Raised when token is invalid or expired."""

    pass


class AuthService:
    """
    Authentication service for user management.

    Handles user registration, login, and token refresh operations.
    """

    def __init__(self, db: Session):
        """
        Initialize auth service with database session.

        Args:
            db: SQLAlchemy database session
        """
        self.db = db

    def get_user_by_email(self, email: str) -> Optional[User]:
        """
        Get user by email address.

        Args:
            email: User's email address

        Returns:
            User object if found, None otherwise
        """
        return self.db.query(User).filter(User.email == email).first()

    def get_user_by_id(self, user_id: str) -> Optional[User]:
        """
        Get user by ID.

        Args:
            user_id: User's unique identifier

        Returns:
            User object if found, None otherwise
        """
        return self.db.query(User).filter(User.id == user_id).first()

    def register(self, user_data: UserCreate) -> User:
        """
        Register a new user with email uniqueness check and password hashing.

        Args:
            user_data: User registration data containing email and password

        Returns:
            Created User object

        Raises:
            EmailAlreadyRegisteredError: If email is already registered
        """
        # Check if email already exists
        existing_user = self.get_user_by_email(user_data.email)
        if existing_user:
            logger.warning(f"Registration attempt with existing email: {user_data.email}")
            raise EmailAlreadyRegisteredError("Email already registered")

        # Hash password and create user
        hashed_password = hash_password(user_data.password)

        new_user = User(
            email=user_data.email,
            password_hash=hashed_password,
            role=UserRole.USER,
            is_active=True,
        )

        try:
            self.db.add(new_user)
            self.db.commit()
            self.db.refresh(new_user)
            logger.info(f"User registered successfully: {new_user.email}")
            return new_user
        except IntegrityError:
            # Handle race condition where email was registered between check and insert
            self.db.rollback()
            logger.warning(f"Race condition: email already registered: {user_data.email}")
            raise EmailAlreadyRegisteredError("Email already registered")

    def login(self, email: str, password: str) -> TokenPair:
        """
        Authenticate user and return token pair.

        Args:
            email: User's email address
            password: User's plain text password

        Returns:
            TokenPair containing access_token and refresh_token

        Raises:
            InvalidCredentialsError: If email doesn't exist or password is wrong
        """
        # Find user by email
        user = self.get_user_by_email(email)
        if not user:
            logger.warning(f"Login attempt with non-existent email: {email}")
            raise InvalidCredentialsError("Invalid credentials")

        # Check if user is active
        if not user.is_active:
            logger.warning(f"Login attempt for inactive user: {email}")
            raise InvalidCredentialsError("Invalid credentials")

        # Verify password
        if not verify_password(password, user.password_hash):
            logger.warning(f"Login attempt with wrong password for: {email}")
            raise InvalidCredentialsError("Invalid credentials")

        # Generate tokens
        access_token = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role.value,
        )
        refresh_token = create_refresh_token(user_id=user.id)

        logger.info(f"User logged in successfully: {email}")

        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
        )

    def refresh_token(self, refresh_token: str) -> TokenPair:
        """
        Generate new token pair from valid refresh token.

        Args:
            refresh_token: Valid JWT refresh token

        Returns:
            New TokenPair containing access_token and refresh_token

        Raises:
            InvalidTokenError: If refresh token is invalid, expired, or wrong type
        """
        try:
            # Decode and validate refresh token
            payload = decode_token(refresh_token)

            # Verify token type
            if payload.get("token_type") != "refresh":
                logger.warning("Token refresh attempt with non-refresh token")
                raise InvalidTokenError("Invalid token type")

            user_id = payload.get("user_id")
            if not user_id:
                logger.warning("Token refresh attempt with missing user_id")
                raise InvalidTokenError("Invalid token")

            # Verify user still exists and is active
            user = self.get_user_by_id(user_id)
            if not user:
                logger.warning(f"Token refresh for non-existent user: {user_id}")
                raise InvalidTokenError("Invalid token")

            if not user.is_active:
                logger.warning(f"Token refresh for inactive user: {user_id}")
                raise InvalidTokenError("Invalid token")

            # Generate new token pair
            new_access_token = create_access_token(
                user_id=user.id,
                email=user.email,
                role=user.role.value,
            )
            new_refresh_token = create_refresh_token(user_id=user.id)

            logger.info(f"Token refreshed successfully for user: {user.email}")

            return TokenPair(
                access_token=new_access_token,
                refresh_token=new_refresh_token,
                token_type="bearer",
            )

        except JWTError as e:
            logger.warning(f"Token refresh failed with JWT error: {e}")
            raise InvalidTokenError("Invalid or expired token")


# Convenience functions for use without class instantiation
def get_auth_service(db: Session) -> AuthService:
    """
    Factory function to create AuthService instance.

    Args:
        db: SQLAlchemy database session

    Returns:
        AuthService instance
    """
    return AuthService(db)
