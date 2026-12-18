from typing import Any

from fastapi import APIRouter, Request, Response, status

from app.api.deps import ACCESS_COOKIE, AppSettings, CurrentUser, DbSession, Limiter
from app.api.rate_limits import LOGIN_FOR_ACCOUNT, limit_login, limit_registration
from app.api.v1.responses import NOT_LOGGED_IN, TOO_MANY
from app.core.config import Settings
from app.core.errors import ErrorResponse
from app.core.security import create_access_token
from app.infrastructure.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

INPUT_ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Malformed request"},
    403: {"model": ErrorResponse, "description": "CSRF header missing"},
    422: {"model": ErrorResponse, "description": "Value not valid"},
    **TOO_MANY,
}


def _cookie_options(settings: Settings) -> dict[str, Any]:
    """Deleting a cookie only works with the options that were used to set it."""
    return {
        "path": "/api",
        "httponly": True,
        "secure": settings.secure_cookies,
        "samesite": "lax",
    }


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserResponse,
    responses={
        **INPUT_ERRORS,
        409: {"model": ErrorResponse, "description": "Email already registered"},
    },
)
def register(payload: RegisterRequest, request: Request, db: DbSession, limiter: Limiter) -> User:
    """Create a customer account. This does not log the customer in."""
    limit_registration(limiter, request)
    return auth_service.register_customer(
        db, email=payload.email, password=payload.password.get_secret_value()
    )


@router.post(
    "/login",
    response_model=UserResponse,
    responses={
        **INPUT_ERRORS,
        401: {"model": ErrorResponse, "description": "Wrong email or password"},
    },
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
) -> User:
    """Log in. The access token is set as an HttpOnly cookie and is not in the body."""
    account = limit_login(limiter, request, payload.email)
    user = auth_service.authenticate(
        db, email=payload.email, password=payload.password.get_secret_value()
    )
    limiter.reset(LOGIN_FOR_ACCOUNT, account)
    response.set_cookie(
        ACCESS_COOKIE,
        create_access_token(user.id, settings),
        max_age=settings.access_token_minutes * 60,
        **_cookie_options(settings),
    )
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, settings: AppSettings) -> None:
    """Remove the cookie from this browser. Works whether or not the login is still valid."""
    response.delete_cookie(ACCESS_COOKIE, **_cookie_options(settings))


@router.get("/me", response_model=UserResponse, responses=NOT_LOGGED_IN)
def me(user: CurrentUser) -> User:
    return user
