"""API entry point: `uvicorn app.main:app`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from httpx import BaseTransport

from app.api.deps import require_csrf_header
from app.api.v1 import admin, auth, bookings, health, owner, payments, venues
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.celery_app import ExpiryQueue
from app.infrastructure.database import build_engine, build_session_factory, build_session_limit
from app.infrastructure.razorpay import RazorpayGateway
from app.infrastructure.redis import RedisGuard


def create_app(
    settings: Settings | None = None, payment_transport: BaseTransport | None = None
) -> FastAPI:
    """Tests pass a `payment_transport` that stands in for Razorpay."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    engine = build_engine(settings)
    guard = RedisGuard()
    cache = AvailabilityCache(settings, guard)
    queue = ExpiryQueue(settings, guard)
    gateway = RazorpayGateway(settings, payment_transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        gateway.close()
        queue.close()
        cache.close()
        engine.dispose()

    app = FastAPI(title="SlotFlow API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = build_session_factory(engine)
    app.state.availability_cache = cache
    app.state.expiry_queue = queue
    app.state.payment_gateway = gateway
    app.state.session_limit = build_session_limit(settings)
    register_error_handlers(app)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(health.router)
    # Razorpay calls this one. It checks a signature instead of the CSRF header.
    api_v1.include_router(payments.router)
    # Every router that browsers use needs the CSRF check.
    for router in (auth.router, venues.router, owner.router, bookings.router, admin.router):
        api_v1.include_router(router, dependencies=[Depends(require_csrf_header)])
    app.include_router(api_v1)
    return app


app = create_app()
