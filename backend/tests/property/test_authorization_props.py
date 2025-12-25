"""
Property-based tests for Authorization.

Tests correctness properties defined in the design document for API authorization.

**Property 10: Protected Endpoint Authorization**
**Property 11: Admin-Only Endpoint Enforcement**
**Validates: Requirements 12.1, 12.3**
"""

from unittest.mock import MagicMock, patch, AsyncMock
from datetime import timedelta

import pytest
from hypothesis import given, strategies as st, assume, settings
from fastapi import HTTPException

from app.models.user import User, UserRole
from app.core.security import create_access_token, create_refresh_token


# ============================================================================
# Strategies for generating test data
# ============================================================================

# Strategy for valid user IDs
user_id_strategy = st.text(
    min_size=10, max_size=50, alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"), whitelist_characters="-_")
).filter(lambda x: len(x.strip()) >= 10)

# Strategy for valid emails
valid_email_strategy = st.emails()

# Strategy for user roles
user_role_strategy = st.sampled_from([UserRole.USER, UserRole.ADMIN])


# ============================================================================
# Property 10: Protected Endpoint Authorization
# ============================================================================


class TestProtectedEndpointAuthorization:
    """
    **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
    **Validates: Requirements 12.1**

    For any request to protected endpoint without valid token,
    the system SHALL return HTTP 401 "Not authenticated".
    """

    @pytest.mark.asyncio
    @given(random_string=st.text(min_size=1, max_size=100))
    async def test_invalid_token_returns_401(self, random_string: str):
        """
        **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
        **Validates: Requirements 12.1**

        For any invalid token string, get_current_user SHALL raise
        HTTPException with status 401.
        """
        from app.api.deps import get_current_user

        # Skip strings that might accidentally be valid JWT format
        assume(random_string.count(".") != 2)

        # Create mock database session
        mock_db = MagicMock()

        # Attempt to get current user with invalid token
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(token=random_string, db=mock_db)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Not authenticated"

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy)
    async def test_refresh_token_rejected_for_auth(self, user_id: str, email: str):
        """
        **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
        **Validates: Requirements 12.1**

        For any refresh token (not access token), get_current_user SHALL
        raise HTTPException with status 401.
        """
        from app.api.deps import get_current_user

        # Create a refresh token (not access token)
        refresh_token = create_refresh_token(user_id)

        # Create mock database session
        mock_db = MagicMock()

        # Attempt to use refresh token for authentication
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(token=refresh_token, db=mock_db)

        assert exc_info.value.status_code == 401
        assert exc_info.value.detail == "Not authenticated"

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy, role=user_role_strategy)
    async def test_valid_access_token_returns_user(self, user_id: str, email: str, role: UserRole):
        """
        **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
        **Validates: Requirements 12.2**

        For any valid access token with existing active user,
        get_current_user SHALL return the User object.
        """
        from app.api.deps import get_current_user

        # Create a valid access token
        access_token = create_access_token(user_id=user_id, email=email, role=role.value)

        # Create mock user
        mock_user = User(
            id=user_id,
            email=email,
            password_hash="$2b$12$fakehash",
            role=role,
            is_active=True,
        )

        # Create mock database session
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        # Get current user should return the user
        result = await get_current_user(token=access_token, db=mock_db)

        assert result.id == user_id
        assert result.email == email
        assert result.role == role

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy)
    async def test_inactive_user_rejected(self, user_id: str, email: str):
        """
        **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
        **Validates: Requirements 12.1**

        For any valid token but inactive user, get_current_user SHALL
        raise HTTPException with status 401.
        """
        from app.api.deps import get_current_user

        # Create a valid access token
        access_token = create_access_token(user_id=user_id, email=email, role=UserRole.USER.value)

        # Create mock inactive user
        mock_user = User(
            id=user_id,
            email=email,
            password_hash="$2b$12$fakehash",
            role=UserRole.USER,
            is_active=False,  # Inactive user
        )

        # Create mock database session
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = mock_user

        # Get current user should raise 401 for inactive user
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(token=access_token, db=mock_db)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy)
    async def test_nonexistent_user_rejected(self, user_id: str, email: str):
        """
        **Feature: infrastructure-setup, Property 10: Protected Endpoint Authorization**
        **Validates: Requirements 12.1**

        For any valid token but non-existent user, get_current_user SHALL
        raise HTTPException with status 401.
        """
        from app.api.deps import get_current_user

        # Create a valid access token
        access_token = create_access_token(user_id=user_id, email=email, role=UserRole.USER.value)

        # Create mock database session that returns None (user not found)
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        # Get current user should raise 401 for non-existent user
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(token=access_token, db=mock_db)

        assert exc_info.value.status_code == 401


# ============================================================================
# Property 11: Admin-Only Endpoint Enforcement
# ============================================================================


class TestAdminOnlyEndpointEnforcement:
    """
    **Feature: infrastructure-setup, Property 11: Admin-Only Endpoint Enforcement**
    **Validates: Requirements 12.3**

    For any non-admin user accessing admin-only endpoint,
    the system SHALL return HTTP 403 "Forbidden".
    """

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy)
    async def test_non_admin_user_rejected(self, user_id: str, email: str):
        """
        **Feature: infrastructure-setup, Property 11: Admin-Only Endpoint Enforcement**
        **Validates: Requirements 12.3**

        For any user with role=USER, get_current_admin SHALL raise
        HTTPException with status 403.
        """
        from app.api.deps import get_current_admin

        # Create mock non-admin user
        mock_user = User(
            id=user_id,
            email=email,
            password_hash="$2b$12$fakehash",
            role=UserRole.USER,  # Non-admin role
            is_active=True,
        )

        # Attempt to access admin-only endpoint
        with pytest.raises(HTTPException) as exc_info:
            await get_current_admin(current_user=mock_user)

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Forbidden"

    @pytest.mark.asyncio
    @given(user_id=user_id_strategy, email=valid_email_strategy)
    async def test_admin_user_allowed(self, user_id: str, email: str):
        """
        **Feature: infrastructure-setup, Property 11: Admin-Only Endpoint Enforcement**
        **Validates: Requirements 12.4**

        For any user with role=ADMIN, get_current_admin SHALL return
        the User object.
        """
        from app.api.deps import get_current_admin

        # Create mock admin user
        mock_user = User(
            id=user_id,
            email=email,
            password_hash="$2b$12$fakehash",
            role=UserRole.ADMIN,  # Admin role
            is_active=True,
        )

        # Admin should be allowed
        result = await get_current_admin(current_user=mock_user)

        assert result.id == user_id
        assert result.email == email
        assert result.role == UserRole.ADMIN
