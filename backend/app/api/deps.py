"""Request dependencies: settings, database, Redis, the current user and CSRF protection.

The access token lives in an HttpOnly cookie, so page scripts cannot read it. Browsers attach
cookies by themselves, so requests that change something must also carry a custom header. Another
site cannot send that header without a CORS preflight, and this API approves none.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Request, Security
from fastapi.security import APIKeyCookie
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import add_to_log_context
from app.core.security import InvalidTokenError, read_access_token
from app.domain.access import ensure_role
from app.domain.errors import AuthenticationError, PermissionDeniedError
from app.domain.users import Actor, Role
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import ExpiryQueue
from app.infrastructure.database import get_db
from app.infrastructure.models import User
from app.infrastructure.rate_limiter import RateLimiter
from app.infrastructure.razorpay import RazorpayGateway
from app.services import auth_service

ACCESS_COOKIE = "slotflow_access"
CSRF_HEADER = "X-SlotFlow-Request"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

access_cookie = APIKeyCookie(
    name=ACCESS_COOKIE,
    scheme_name="Login cookie",
    description="Set by `POST /api/v1/auth/login`.",
    auto_error=False,
)

DbSession = Annotated[Session, Depends(get_db)]


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


def get_availability_cache(request: Request) -> AvailabilityCache:
    cache: AvailabilityCache = request.app.state.availability_cache
    return cache


def get_expiry_queue(request: Request) -> ExpiryQueue:
    queue: ExpiryQueue = request.app.state.expiry_queue
    return queue


def get_payment_gateway(request: Request) -> RazorpayGateway:
    gateway: RazorpayGateway = request.app.state.payment_gateway
    return gateway


def get_rate_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
Payments = Annotated[RazorpayGateway, Depends(get_payment_gateway)]
Cache = Annotated[AvailabilityCache, Depends(get_availability_cache)]
Queue = Annotated[ExpiryQueue, Depends(get_expiry_queue)]


def require_csrf_header(
    request: Request,
    marker: Annotated[
        str | None, Header(alias=CSRF_HEADER, description="Send `1` on every change.")
    ] = None,
) -> None:
    if request.method not in SAFE_METHODS and marker != "1":
        raise PermissionDeniedError("csrf_header_missing", "The request was blocked.")


def get_current_user(
    token: Annotated[str | None, Security(access_cookie)], db: DbSession, settings: AppSettings
) -> User:
    try:
        user_id = read_access_token(token or "", settings)
    except InvalidTokenError:
        raise AuthenticationError("not_authenticated", "Please log in.") from None
    add_to_log_context(actor_id=user_id)
    return auth_service.get_active_user(db, user_id)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_actor(user: CurrentUser) -> Actor:
    return user.actor


CurrentActor = Annotated[Actor, Depends(get_actor)]


def require_role(*allowed: Role) -> Callable[[Actor], Actor]:
    """Allow only these roles. Object ownership is checked separately, in the service."""

    def dependency(actor: CurrentActor) -> Actor:
        ensure_role(actor, *allowed)
        return actor

    return dependency
