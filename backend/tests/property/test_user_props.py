"""
Property-based tests for User model and schemas.

Tests correctness properties defined in the design document.
"""

from datetime import datetime, timezone

from hypothesis import given, strategies as st

from app.models.user import User, UserRole
from app.schemas.user_schema import UserResponse


# Strategies for generating test data
email_strategy = st.emails()
password_hash_strategy = st.text(min_size=60, max_size=60, alphabet=st.characters(whitelist_categories=("L", "N")))
role_strategy = st.sampled_from([UserRole.ADMIN, UserRole.USER])


class TestPasswordExclusion:
    """
    **Feature: infrastructure-setup, Property 1: Password Never Exposed in Response**
    **Validates: Requirements 9.5**

    For any user registration or user query response, the response body
    SHALL NOT contain the password or password_hash field.
    """

    @given(
        email=email_strategy,
        password_hash=password_hash_strategy,
        role=role_strategy,
        is_active=st.booleans(),
    )
    def test_user_response_excludes_password_hash(
        self,
        email: str,
        password_hash: str,
        role: UserRole,
        is_active: bool,
    ):
        """
        **Feature: infrastructure-setup, Property 1: Password Never Exposed in Response**
        **Validates: Requirements 9.5**

        For any User object with any password_hash value, when converted to
        UserResponse, the password_hash field SHALL NOT be present in the output.
        """
        # Create a mock User object with all required fields
        user = User(
            id="550e8400-e29b-41d4-a716-446655440000",
            email=email,
            password_hash=password_hash,
            role=role,
            is_active=is_active,
            created_at=datetime.now(timezone.utc),
            updated_at=None,
        )

        # Convert to UserResponse schema
        response = UserResponse.model_validate(user)

        # Get the response as dict
        response_dict = response.model_dump()

        # Property: password_hash should NEVER be in the response
        assert "password_hash" not in response_dict, "password_hash should not be exposed in UserResponse"
        assert "password" not in response_dict, "password should not be exposed in UserResponse"

        # Verify the response contains expected fields
        assert response_dict["id"] == user.id
        assert response_dict["email"] == user.email
        assert response_dict["role"] == user.role
        assert response_dict["is_active"] == user.is_active
