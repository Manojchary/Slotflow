"""How often one person may try something. Booking rules never depend on these limits."""

import hashlib
from ipaddress import IPv6Address, ip_address
from uuid import UUID

from fastapi import Request

from app.domain.errors import RateLimitedError
from app.infrastructure.rate_limiter import Limit, RateLimiter

# Guessing the password of one account from one address.
LOGIN_FOR_ACCOUNT = Limit("login-account", attempts=10, seconds=300)
# Trying many accounts from one address. An office can share one, so this is generous.
LOGIN_FROM_ADDRESS = Limit("login-address", attempts=100, seconds=300)
REGISTER_FROM_ADDRESS = Limit("register-address", attempts=30, seconds=3600)
# Also bounds how many slots one person can block, because a hold lasts 5 minutes.
HOLD_BY_USER = Limit("hold-user", attempts=20, seconds=300)


def limit_login(limiter: RateLimiter, request: Request, email: str) -> str:
    """Return the subject to reset after a successful login."""
    address = _client_address(request)
    _count(limiter, LOGIN_FROM_ADDRESS, address)
    # An account alone is not limited, or anyone could lock its owner out. Redis gets no emails.
    account = hashlib.sha256(f"{address} {email.strip().lower()}".encode()).hexdigest()
    _count(limiter, LOGIN_FOR_ACCOUNT, account)
    return account


def limit_registration(limiter: RateLimiter, request: Request) -> None:
    _count(limiter, REGISTER_FROM_ADDRESS, _client_address(request))


def limit_holds(limiter: RateLimiter, user_id: UUID) -> None:
    _count(limiter, HOLD_BY_USER, str(user_id))


def _count(limiter: RateLimiter, limit: Limit, subject: str) -> None:
    wait_seconds = limiter.count(limit, subject)
    if wait_seconds is not None:
        raise RateLimitedError(wait_seconds)


def _client_address(request: Request) -> str:
    """The customer's address. Behind a proxy, set CLIENT_ADDRESS_HEADER."""
    host = request.client.host if request.client else "unknown"
    header = request.app.state.settings.client_address_header
    if header and header in request.headers:
        # CloudFront writes the address and the port, such as 198.51.100.7:50123.
        host = request.headers[header].rpartition(":")[0]
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address) and address.ipv4_mapped is None:
        # One customer usually controls a whole /64 network.
        return address.exploded[:19]
    return str(address)
