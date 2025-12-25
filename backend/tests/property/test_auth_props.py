"""
Property-based tests for Authentication Service.

Tests correctness properties defined in the design document for registration and login.
"""

import re
from unittest.mock import MagicMock, patch

import pytest
from hypothesis import given, strategies as st, assume, settings
from pydantic import ValidationError

from app.schemas.user_schema import UserCreate, TokenPair
from app.services.auth_service import (
    AuthService,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from app.models.user import User, UserRole
from app.core.security import create_refresh_token


# ============================================================================
# Strategies for generating test data
# ============================================================================


# Strategy for invalid emails (strings that don't match email format)
def is_invalid_email(s: str) -> bool:
    """Check if string is NOT a valid email format."""
    # Basic email regex pattern
    email_pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    return not bool(re.match(email_pattern, s))


invalid_email_strategy = st.text(min_size=1, max_size=100).filter(is_invalid_email)

# Strategy for short passwords (less than 8 characters)
short_password_strategy = st.text(min_size=0, max_size=7)

# Strategy for valid passwords (8+ characters, max 72 bytes for bcrypt)
# Using only ASCII characters to ensure byte length equals character length
valid_password_strategy = st.text(
    min_size=8, max_size=50, alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*"
).filter(lambda x: len(x.strip()) >= 8)

# Strategy for valid emails
valid_email_strategy = st.emails()


# ============================================================================
# Property 2: Invalid Email Rejection
# ============================================================================


class TestInvalidEmailRejection:
    """
    **Feature: infrastructure-setup, Property 2: Invalid Email Rejection**
    **Validates: Requirements 9.3**

    For any string that does not match valid email format (RFC 5322),
    registration SHALL return HTTP 422 validation error.
    """

    @given(invalid_email=invalid_email_strategy)
    def test_invalid_email_rejected_at_schema_level(self, invalid_email: str):
        """
        **Feature: infrastructure-setup, Property 2: Invalid Email Rejection**
        **Validates: Requirements 9.3**

        For any string that is not a valid email format, UserCreate schema
        validation SHALL raise ValidationError.
        """
        # Skip empty strings as they may have different validation
        assume(len(invalid_email.strip()) > 0)

        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email=invalid_email, password="validpassword123")

        # Verify the error is related to email validation
        errors = exc_info.value.errors()
        assert any(
            error.get("loc") == ("email",) or "email" in str(error) for error in errors
        ), f"Expected email validation error, got: {errors}"


# ============================================================================
# Property 3: Short Password Rejection
# ============================================================================


class TestShortPasswordRejection:
    """
    **Feature: infrastructure-setup, Property 3: Short Password Rejection**
    **Validates: Requirements 9.4**

    For any password string with length less than 8 characters,
    registration SHALL return HTTP 422 validation error.
    """

    @given(short_password=short_password_strategy)
    def test_short_password_rejected_at_schema_level(self, short_password: str):
        """
        **Feature: infrastructure-setup, Property 3: Short Password Rejection**
        **Validates: Requirements 9.4**

        For any password with length < 8, UserCreate schema validation
        SHALL raise ValidationError.
        """
        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="test@example.com", password=short_password)

        # Verify the error is related to password validation
        errors = exc_info.value.errors()
        assert any(
            error.get("loc") == ("password",) or "password" in str(error) for error in errors
        ), f"Expected password validation error, got: {errors}"


# ============================================================================
# Property 4: Duplicate Email Prevention
# ============================================================================


class TestDuplicateEmailPrevention:
    """
    **Feature: infrastructure-setup, Property 4: Duplicate Email Prevention**
    **Validates: Requirements 9.2**

    For any email that already exists in the database, registration attempt
    SHALL return HTTP 400 with "Email already registered" error.
    """

    @given(email=valid_email_strategy, password=valid_password_strategy)
    def test_duplicate_email_raises_error(self, email: str, password: str):
        """
        **Feature: infrastructure-setup, Property 4: Duplicate Email Prevention**
        **Validates: Requirements 9.2**

        For any email that already exists in the database, attempting to
        register with that email SHALL raise EmailAlreadyRegisteredError.
        """
        # Create mock database session
        mock_db = MagicMock()

        # Create existing user with the same email (use fake hash, no need for real hashing)
        existing_user = User(
            id="existing-user-id",
            email=email,
            password_hash="$2b$12$fakehashforexistinguser1234567890",  # Fake bcrypt hash
            role=UserRole.USER,
            is_active=True,
        )

        # Mock the query to return existing user
        mock_db.query.return_value.filter.return_value.first.return_value = existing_user

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Create valid user data
        user_data = UserCreate(email=email, password=password)

        # Attempt to register should raise EmailAlreadyRegisteredError
        with pytest.raises(EmailAlreadyRegisteredError) as exc_info:
            auth_service.register(user_data)

        assert "Email already registered" in str(exc_info.value)


# ============================================================================
# Property 5: Valid Credentials Return Tokens
# ============================================================================


class TestValidCredentialsReturnTokens:
    """
    **Feature: infrastructure-setup, Property 5: Valid Credentials Return Tokens**
    **Validates: Requirements 10.1**

    For any valid email/password combination, login SHALL return both
    access_token and refresh_token with correct structure.
    """

    @given(email=valid_email_strategy, password=valid_password_strategy)
    @settings(deadline=None)
    def test_valid_credentials_return_token_pair(self, email: str, password: str):
        """
        **Feature: infrastructure-setup, Property 5: Valid Credentials Return Tokens**
        **Validates: Requirements 10.1**

        For any valid credentials, login SHALL return TokenPair with
        access_token, refresh_token, and token_type.
        """
        from app.core.security import hash_password

        # Create mock database session
        mock_db = MagicMock()

        # Hash the password for the existing user
        hashed_password = hash_password(password)

        # Create existing user with matching credentials
        existing_user = User(
            id="test-user-id-12345",
            email=email,
            password_hash=hashed_password,
            role=UserRole.USER,
            is_active=True,
        )

        # Mock the query to return existing user
        mock_db.query.return_value.filter.return_value.first.return_value = existing_user

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Login should return TokenPair
        result = auth_service.login(email, password)

        # Verify result is TokenPair with required fields
        assert isinstance(result, TokenPair)
        assert result.access_token is not None
        assert result.refresh_token is not None
        assert result.token_type == "bearer"
        assert len(result.access_token) > 0
        assert len(result.refresh_token) > 0


# ============================================================================
# Property 6: Invalid Credentials Rejection
# ============================================================================


class TestInvalidCredentialsRejection:
    """
    **Feature: infrastructure-setup, Property 6: Invalid Credentials Rejection**
    **Validates: Requirements 10.2, 10.5**

    For any invalid email or password, login SHALL return HTTP 401
    "Invalid credentials".
    """

    @given(email=valid_email_strategy, password=valid_password_strategy)
    def test_wrong_password_rejected(self, email: str, password: str):
        """
        **Feature: infrastructure-setup, Property 6: Invalid Credentials Rejection**
        **Validates: Requirements 10.2**

        For any wrong password, login SHALL raise InvalidCredentialsError.
        """
        from app.core.security import hash_password

        # Ensure password bytes don't exceed bcrypt's 72-byte limit
        password_bytes = password.encode("utf-8")
        if len(password_bytes) > 72:
            password = password_bytes[:72].decode("utf-8", errors="ignore")

        # Create mock database session
        mock_db = MagicMock()

        # Hash a DIFFERENT password for the existing user
        hashed_password = hash_password("differentpassword123")

        # Create existing user with different password
        existing_user = User(
            id="test-user-id-12345",
            email=email,
            password_hash=hashed_password,
            role=UserRole.USER,
            is_active=True,
        )

        # Mock the query to return existing user
        mock_db.query.return_value.filter.return_value.first.return_value = existing_user

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Login with wrong password should raise InvalidCredentialsError
        with pytest.raises(InvalidCredentialsError):
            auth_service.login(email, password)

    @given(email=valid_email_strategy, password=valid_password_strategy)
    def test_nonexistent_email_rejected(self, email: str, password: str):
        """
        **Feature: infrastructure-setup, Property 6: Invalid Credentials Rejection**
        **Validates: Requirements 10.5**

        For any non-existent email, login SHALL raise InvalidCredentialsError.
        """
        # Create mock database session
        mock_db = MagicMock()

        # Mock the query to return None (user not found)
        mock_db.query.return_value.filter.return_value.first.return_value = None

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Login with non-existent email should raise InvalidCredentialsError
        with pytest.raises(InvalidCredentialsError):
            auth_service.login(email, password)


# ============================================================================
# Property 7: Token Refresh with Valid Refresh Token
# ============================================================================


class TestTokenRefreshWithValidToken:
    """
    **Feature: infrastructure-setup, Property 7: Token Refresh with Valid Refresh Token**
    **Validates: Requirements 10.4**

    For any valid, non-expired refresh token, token refresh endpoint SHALL
    return new access_token and refresh_token.
    """

    @given(email=valid_email_strategy)
    def test_valid_refresh_token_returns_new_tokens(self, email: str):
        """
        **Feature: infrastructure-setup, Property 7: Token Refresh with Valid Refresh Token**
        **Validates: Requirements 10.4**

        For any valid refresh token, refresh SHALL return new TokenPair.
        """
        # Create mock database session
        mock_db = MagicMock()

        user_id = "test-user-id-12345"

        # Create existing user
        existing_user = User(
            id=user_id,
            email=email,
            password_hash="$2b$12$fakehashforexistinguser1234567890",
            role=UserRole.USER,
            is_active=True,
        )

        # Mock the query to return existing user
        mock_db.query.return_value.filter.return_value.first.return_value = existing_user

        # Create a valid refresh token
        valid_refresh_token = create_refresh_token(user_id)

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Refresh should return new TokenPair
        result = auth_service.refresh_token(valid_refresh_token)

        # Verify result is TokenPair with required fields
        assert isinstance(result, TokenPair)
        assert result.access_token is not None
        assert result.refresh_token is not None
        assert result.token_type == "bearer"
        assert len(result.access_token) > 0
        assert len(result.refresh_token) > 0

    @given(email=valid_email_strategy)
    def test_invalid_refresh_token_rejected(self, email: str):
        """
        **Feature: infrastructure-setup, Property 7: Token Refresh with Valid Refresh Token**
        **Validates: Requirements 10.4**

        For any invalid refresh token, refresh SHALL raise InvalidTokenError.
        """
        # Create mock database session
        mock_db = MagicMock()

        # Create auth service with mocked db
        auth_service = AuthService(mock_db)

        # Refresh with invalid token should raise InvalidTokenError
        with pytest.raises(InvalidTokenError):
            auth_service.refresh_token("invalid.token.here")
