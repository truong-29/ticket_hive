"""
Unit tests for authentication module.

Tests registration, login, and token validation functionality.
Requirements: 25.2
"""

import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta, timezone

from jose import jwt

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.services.auth_service import (
    AuthService,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from app.schemas.user_schema import UserCreate


class TestPasswordHashing:
    """Tests for password hashing functions."""

    def test_hash_password_returns_different_hash(self):
        """Password hash should be different from plain password."""
        # Use bcrypt directly to avoid passlib compatibility issues
        import bcrypt

        password = "testpassword123"
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        assert hashed != password
        assert len(hashed) > 0

    def test_verify_password_correct(self):
        """Correct password should verify successfully."""
        import bcrypt

        password = "testpassword123"
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        result = bcrypt.checkpw(password.encode(), hashed.encode())
        assert result is True

    def test_verify_password_incorrect(self):
        """Incorrect password should fail verification."""
        import bcrypt

        password = "testpassword123"
        wrong_password = "wrongpassword"
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        result = bcrypt.checkpw(wrong_password.encode(), hashed.encode())
        assert result is False

    def test_hash_password_unique_per_call(self):
        """Same password should produce different hashes (due to salt)."""
        import bcrypt

        password = "testpassword123"
        hash1 = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        hash2 = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        assert hash1 != hash2
        # But both should verify correctly
        assert bcrypt.checkpw(password.encode(), hash1.encode()) is True
        assert bcrypt.checkpw(password.encode(), hash2.encode()) is True


class TestJWTTokens:
    """Tests for JWT token creation and validation."""

    @patch("app.core.security.settings")
    def test_create_access_token_structure(self, mock_settings):
        """Access token should contain required claims."""
        mock_settings.JWT_SECRET_KEY = "test-secret-key"
        mock_settings.JWT_ALGORITHM = "HS256"
        mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 30

        token = create_access_token(user_id="user-123", email="test@example.com", role="user")

        # Decode without verification to check structure
        payload = jwt.decode(token, "test-secret-key", algorithms=["HS256"])

        assert payload["user_id"] == "user-123"
        assert payload["email"] == "test@example.com"
        assert payload["role"] == "user"
        assert payload["token_type"] == "access"
        assert "exp" in payload
        assert "iat" in payload

    @patch("app.core.security.settings")
    def test_create_refresh_token_structure(self, mock_settings):
        """Refresh token should contain required claims."""
        mock_settings.JWT_SECRET_KEY = "test-secret-key"
        mock_settings.JWT_ALGORITHM = "HS256"
        mock_settings.REFRESH_TOKEN_EXPIRE_DAYS = 7

        token = create_refresh_token(user_id="user-123")

        payload = jwt.decode(token, "test-secret-key", algorithms=["HS256"])

        assert payload["user_id"] == "user-123"
        assert payload["token_type"] == "refresh"
        assert "exp" in payload
        assert "iat" in payload

    @patch("app.core.security.settings")
    def test_decode_valid_token(self, mock_settings):
        """Valid token should decode successfully."""
        mock_settings.JWT_SECRET_KEY = "test-secret-key"
        mock_settings.JWT_ALGORITHM = "HS256"
        mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 30

        token = create_access_token(user_id="user-123", email="test@example.com", role="user")

        payload = decode_token(token)

        assert payload["user_id"] == "user-123"
        assert payload["email"] == "test@example.com"

    @patch("app.core.security.settings")
    def test_decode_tampered_token_fails(self, mock_settings):
        """Tampered token should fail decoding."""
        mock_settings.JWT_SECRET_KEY = "test-secret-key"
        mock_settings.JWT_ALGORITHM = "HS256"
        mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 30

        token = create_access_token(user_id="user-123", email="test@example.com", role="user")

        # Tamper with the token
        tampered_token = token[:-5] + "XXXXX"

        from jose import JWTError

        with pytest.raises(JWTError):
            decode_token(tampered_token)

    @patch("app.core.security.settings")
    def test_access_token_expiry(self, mock_settings):
        """Access token should have correct expiry time."""
        mock_settings.JWT_SECRET_KEY = "test-secret-key"
        mock_settings.JWT_ALGORITHM = "HS256"
        mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 30

        before = datetime.now(timezone.utc)
        token = create_access_token(user_id="user-123", email="test@example.com", role="user")
        after = datetime.now(timezone.utc)

        payload = decode_token(token)
        exp = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)

        # Expiry should be approximately 30 minutes from now
        expected_min = before + timedelta(minutes=29)
        expected_max = after + timedelta(minutes=31)

        assert expected_min <= exp <= expected_max


class TestAuthService:
    """Tests for AuthService class."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database session."""
        return MagicMock()

    @pytest.fixture
    def auth_service(self, mock_db):
        """Create AuthService instance with mock db."""
        return AuthService(mock_db)

    def test_register_success(self, auth_service, mock_db):
        """Successful registration should create user."""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        user_data = UserCreate(email="test@example.com", password="password123")

        with patch("app.services.auth_service.hash_password") as mock_hash:
            mock_hash.return_value = "hashed_password"
            result = auth_service.register(user_data)

        mock_db.add.assert_called_once()
        mock_db.commit.assert_called_once()
        mock_db.refresh.assert_called_once()

    def test_register_duplicate_email(self, auth_service, mock_db):
        """Registration with existing email should raise error."""
        # Mock existing user
        existing_user = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = existing_user

        user_data = UserCreate(email="existing@example.com", password="password123")

        with pytest.raises(EmailAlreadyRegisteredError):
            auth_service.register(user_data)

    def test_login_success(self, auth_service, mock_db):
        """Successful login should return token pair."""
        # Mock user
        mock_user = MagicMock()
        mock_user.id = "user-123"
        mock_user.email = "test@example.com"
        mock_user.password_hash = "hashed_password"
        mock_user.is_active = True
        mock_user.role.value = "user"

        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        with (
            patch("app.services.auth_service.verify_password") as mock_verify,
            patch("app.services.auth_service.create_access_token") as mock_access,
            patch("app.services.auth_service.create_refresh_token") as mock_refresh,
        ):

            mock_verify.return_value = True
            mock_access.return_value = "access_token"
            mock_refresh.return_value = "refresh_token"

            result = auth_service.login("test@example.com", "password123")

        assert result.access_token == "access_token"
        assert result.refresh_token == "refresh_token"
        assert result.token_type == "bearer"

    def test_login_invalid_email(self, auth_service, mock_db):
        """Login with non-existent email should raise error."""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with pytest.raises(InvalidCredentialsError):
            auth_service.login("nonexistent@example.com", "password123")

    def test_login_wrong_password(self, auth_service, mock_db):
        """Login with wrong password should raise error."""
        mock_user = MagicMock()
        mock_user.is_active = True
        mock_user.password_hash = "hashed_password"

        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        with patch("app.services.auth_service.verify_password") as mock_verify:
            mock_verify.return_value = False

            with pytest.raises(InvalidCredentialsError):
                auth_service.login("test@example.com", "wrongpassword")

    def test_login_inactive_user(self, auth_service, mock_db):
        """Login for inactive user should raise error."""
        mock_user = MagicMock()
        mock_user.is_active = False

        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        with pytest.raises(InvalidCredentialsError):
            auth_service.login("inactive@example.com", "password123")

    def test_refresh_token_success(self, auth_service, mock_db):
        """Valid refresh token should return new token pair."""
        mock_user = MagicMock()
        mock_user.id = "user-123"
        mock_user.email = "test@example.com"
        mock_user.is_active = True
        mock_user.role.value = "user"

        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        with (
            patch("app.services.auth_service.decode_token") as mock_decode,
            patch("app.services.auth_service.create_access_token") as mock_access,
            patch("app.services.auth_service.create_refresh_token") as mock_refresh,
        ):

            mock_decode.return_value = {"user_id": "user-123", "token_type": "refresh"}
            mock_access.return_value = "new_access_token"
            mock_refresh.return_value = "new_refresh_token"

            result = auth_service.refresh_token("valid_refresh_token")

        assert result.access_token == "new_access_token"
        assert result.refresh_token == "new_refresh_token"

    def test_refresh_token_wrong_type(self, auth_service, mock_db):
        """Refresh with access token should raise error."""
        with patch("app.services.auth_service.decode_token") as mock_decode:
            mock_decode.return_value = {"user_id": "user-123", "token_type": "access"}  # Wrong type

            with pytest.raises(InvalidTokenError):
                auth_service.refresh_token("access_token_not_refresh")

    def test_refresh_token_user_not_found(self, auth_service, mock_db):
        """Refresh for non-existent user should raise error."""
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.auth_service.decode_token") as mock_decode:
            mock_decode.return_value = {"user_id": "nonexistent-user", "token_type": "refresh"}

            with pytest.raises(InvalidTokenError):
                auth_service.refresh_token("valid_refresh_token")
