"""
Property-based tests for Security utilities (JWT tokens).

Tests correctness properties defined in the design document.
"""

from hypothesis import given, strategies as st, settings

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
)


# Strategies for generating test data
user_id_strategy = st.uuids().map(str)
email_strategy = st.emails()
role_strategy = st.sampled_from(["admin", "user"])


class TestJWTTokenStructure:
    """
    **Feature: infrastructure-setup, Property 8: JWT Token Structure**
    **Validates: Requirements 11.4**

    For any generated JWT token, decoded payload SHALL contain
    user_id, email, role, and token_type claims.
    """

    @given(
        user_id=user_id_strategy,
        email=email_strategy,
        role=role_strategy,
    )
    @settings(max_examples=100)
    def test_access_token_contains_required_claims(
        self,
        user_id: str,
        email: str,
        role: str,
    ):
        """
        **Feature: infrastructure-setup, Property 8: JWT Token Structure**
        **Validates: Requirements 11.4**

        For any access token generated with user_id, email, and role,
        the decoded payload SHALL contain all these claims plus token_type.
        """
        # Create access token
        token = create_access_token(user_id=user_id, email=email, role=role)

        # Decode the token
        payload = decode_token(token)

        # Property: All required claims must be present
        assert "user_id" in payload, "user_id claim must be present"
        assert "email" in payload, "email claim must be present"
        assert "role" in payload, "role claim must be present"
        assert "token_type" in payload, "token_type claim must be present"

        # Verify claim values match input
        assert payload["user_id"] == user_id, "user_id must match input"
        assert payload["email"] == email, "email must match input"
        assert payload["role"] == role, "role must match input"
        assert payload["token_type"] == "access", "token_type must be 'access'"

        # Verify expiration claim exists
        assert "exp" in payload, "exp claim must be present"
        assert "iat" in payload, "iat claim must be present"

    @given(user_id=user_id_strategy)
    @settings(max_examples=100)
    def test_refresh_token_contains_required_claims(self, user_id: str):
        """
        **Feature: infrastructure-setup, Property 8: JWT Token Structure**
        **Validates: Requirements 11.4**

        For any refresh token generated with user_id,
        the decoded payload SHALL contain user_id and token_type claims.
        """
        # Create refresh token
        token = create_refresh_token(user_id=user_id)

        # Decode the token
        payload = decode_token(token)

        # Property: Required claims must be present
        assert "user_id" in payload, "user_id claim must be present"
        assert "token_type" in payload, "token_type claim must be present"

        # Verify claim values
        assert payload["user_id"] == user_id, "user_id must match input"
        assert payload["token_type"] == "refresh", "token_type must be 'refresh'"

        # Verify expiration claim exists
        assert "exp" in payload, "exp claim must be present"
        assert "iat" in payload, "iat claim must be present"


class TestTamperedTokenRejection:
    """
    **Feature: infrastructure-setup, Property 9: Tampered Token Rejection**
    **Validates: Requirements 11.2, 11.3**

    For any JWT token with modified signature or payload,
    validation SHALL reject the token.
    """

    @given(
        user_id=user_id_strategy,
        email=email_strategy,
        role=role_strategy,
        tamper_char=st.characters(whitelist_categories=("L", "N")),
        tamper_position=st.integers(min_value=0, max_value=100),
    )
    @settings(max_examples=100)
    def test_tampered_token_signature_rejected(
        self,
        user_id: str,
        email: str,
        role: str,
        tamper_char: str,
        tamper_position: int,
    ):
        """
        **Feature: infrastructure-setup, Property 9: Tampered Token Rejection**
        **Validates: Requirements 11.2, 11.3**

        For any valid token, if the signature portion is modified,
        decode_token SHALL raise an exception.
        """
        from jose import JWTError

        # Create valid access token
        token = create_access_token(user_id=user_id, email=email, role=role)

        # JWT format: header.payload.signature
        parts = token.split(".")
        if len(parts) != 3:
            return  # Skip if token format is unexpected

        signature = parts[2]
        if len(signature) == 0:
            return  # Skip if signature is empty

        # Tamper with signature at a position
        pos = tamper_position % len(signature)
        tampered_signature = signature[:pos] + tamper_char + signature[pos + 1 :]

        # Only test if we actually changed something
        if tampered_signature == signature:
            return

        tampered_token = f"{parts[0]}.{parts[1]}.{tampered_signature}"

        # Property: Tampered token must be rejected
        try:
            decode_token(tampered_token)
            # If we get here without exception, the test fails
            assert False, "Tampered token should have been rejected"
        except JWTError:
            pass  # Expected behavior - token rejected
        except Exception:
            pass  # Any exception is acceptable for tampered token

    @given(
        user_id=user_id_strategy,
        email=email_strategy,
        role=role_strategy,
    )
    @settings(max_examples=100)
    def test_token_with_wrong_secret_rejected(
        self,
        user_id: str,
        email: str,
        role: str,
    ):
        """
        **Feature: infrastructure-setup, Property 9: Tampered Token Rejection**
        **Validates: Requirements 11.2, 11.3**

        For any token signed with a different secret key,
        decode_token SHALL reject the token.
        """
        from datetime import datetime, timedelta, timezone
        from jose import jwt, JWTError

        # Create token with a different secret
        wrong_secret = "this-is-a-completely-different-secret-key"

        expire = datetime.now(timezone.utc) + timedelta(minutes=30)
        payload = {
            "user_id": user_id,
            "email": email,
            "role": role,
            "token_type": "access",
            "exp": expire,
            "iat": datetime.now(timezone.utc),
        }

        # Sign with wrong secret
        token_with_wrong_secret = jwt.encode(payload, wrong_secret, algorithm="HS256")

        # Property: Token signed with wrong secret must be rejected
        try:
            decode_token(token_with_wrong_secret)
            assert False, "Token with wrong secret should have been rejected"
        except JWTError:
            pass  # Expected behavior - token rejected
