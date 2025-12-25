"""
TicketHive - Authentication API Endpoints

Provides user registration, login, and token refresh endpoints.

Requirements: 9.1, 10.1, 10.4
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.rate_limit import limiter
from app.schemas.user_schema import (
    LoginRequest,
    RefreshTokenRequest,
    TokenPair,
    UserCreate,
    UserResponse,
)
from app.services.auth_service import (
    AuthService,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description="Create a new user account with email and password.",
)
async def register(
    user_data: UserCreate,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    """
    Register a new user.

    - **email**: Valid email address (must be unique)
    - **password**: Password with minimum 8 characters

    Returns the created user data (excluding password).

    Requirements: 9.1, 9.2, 9.3, 9.4, 9.5
    """
    auth_service = AuthService(db)

    try:
        user = auth_service.register(user_data)
        return UserResponse.model_validate(user)
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )


@router.post(
    "/login",
    response_model=TokenPair,
    summary="User login",
    description="Authenticate user and return access/refresh tokens.",
)
@limiter.limit("5/minute")  # Requirements: 13.3, 10.3 - 5 requests/minute for login
async def login(
    request: Request,
    credentials: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenPair:
    """
    Authenticate user and return JWT tokens.

    - **email**: User's registered email
    - **password**: User's password

    Returns access token (30 min expiry) and refresh token (7 days expiry).

    Requirements: 10.1, 10.2
    """
    auth_service = AuthService(db)

    try:
        tokens = auth_service.login(credentials.email, credentials.password)
        return tokens
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post(
    "/refresh",
    response_model=TokenPair,
    summary="Refresh access token",
    description="Get new access/refresh tokens using a valid refresh token.",
)
async def refresh_token(
    token_request: RefreshTokenRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenPair:
    """
    Refresh access token using refresh token.

    - **refresh_token**: Valid JWT refresh token

    Returns new access token and refresh token pair.

    Requirements: 10.4, 10.5
    """
    auth_service = AuthService(db)

    try:
        tokens = auth_service.refresh_token(token_request.refresh_token)
        return tokens
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
