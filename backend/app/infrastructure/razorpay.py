"""Razorpay in test mode: creating orders and checking webhook signatures.

https://razorpay.com/docs/api/orders/ and https://razorpay.com/docs/webhooks/validate-test/
"""

import hashlib
import hmac
from threading import BoundedSemaphore

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.domain.errors import ServiceUnavailableError
from app.domain.payments import CURRENCY

API_URL = "https://api.razorpay.com/v1"
TIMEOUT = httpx.Timeout(6, connect=3)
# How long a request waits while too many others are already talking to Razorpay.
BUSY_WAIT_SECONDS = 1


class PaymentProviderError(Exception):
    """Razorpay gave no usable order. It may still have created one, so reuse the receipt."""


class _Order(BaseModel):
    id: str
    amount: int
    currency: str
    receipt: str | None
    created_at: int


class _OrderList(BaseModel):
    items: list[_Order]


class RazorpayGateway:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._webhook_secret = settings.razorpay_webhook_secret
        self._key_id = settings.razorpay_key_id
        self._client: httpx.Client | None = None
        if settings.razorpay_key_id and settings.razorpay_key_secret:
            self._client = httpx.Client(
                base_url=API_URL,
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret.get_secret_value()),
                timeout=TIMEOUT,
                transport=transport,
            )
        # A slow provider must not occupy every request that the API can serve.
        self._calls = BoundedSemaphore(
            max(1, (settings.db_pool_size + settings.db_max_overflow) // 2)
        )

    @property
    def key_id(self) -> str:
        """The public half of the API key. Checkout needs it in the browser."""
        if self._client is None or self._key_id is None:
            raise _not_configured()
        return self._key_id

    def create_order(self, *, receipt: str, amount_paise: int, may_exist: bool) -> str:
        """Return the id of the order with this receipt, creating it if necessary.

        Orders have no idempotency header. Razorpay refuses a second order with the same receipt
        instead, so after an unclear answer the existing order is looked up by its receipt.
        """
        if self._client is None:
            raise _not_configured()
        if not self._calls.acquire(timeout=BUSY_WAIT_SECONDS):
            raise PaymentProviderError("too many calls are in progress")
        try:
            order = _find(self._client, receipt, amount_paise) if may_exist else None
            if order is None:
                order = _create(self._client, receipt, amount_paise)
            return order.id
        except httpx.HTTPStatusError as exc:
            raise PaymentProviderError(f"HTTP {exc.response.status_code}") from None
        except (httpx.HTTPError, ValidationError) as exc:
            # The details can include the request, so keep only the type.
            raise PaymentProviderError(type(exc).__name__) from None
        finally:
            self._calls.release()

    def is_authentic(self, body: bytes, signature: str) -> bool:
        """Check a webhook signature over the exact bytes that were received."""
        if self._webhook_secret is None:
            raise _not_configured()
        key = self._webhook_secret.get_secret_value().encode()
        expected = hmac.new(key, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected.encode(), signature.encode())

    def close(self) -> None:
        if self._client is not None:
            self._client.close()


def _create(client: httpx.Client, receipt: str, amount_paise: int) -> _Order:
    response = client.post(
        "/orders", json={"amount": amount_paise, "currency": CURRENCY, "receipt": receipt}
    )
    if response.status_code == httpx.codes.BAD_REQUEST:
        # This is also the answer when the receipt was used before.
        existing = _find(client, receipt, amount_paise)
        if existing is not None:
            return existing
    response.raise_for_status()
    order = _Order.model_validate_json(response.content)
    if not _matches(order, receipt, amount_paise):
        raise PaymentProviderError("the order does not match the request")
    return order


def _find(client: httpx.Client, receipt: str, amount_paise: int) -> _Order | None:
    response = client.get("/orders", params={"receipt": receipt})
    response.raise_for_status()
    orders = _OrderList.model_validate_json(response.content).items
    matching = [order for order in orders if _matches(order, receipt, amount_paise)]
    return min(matching, key=lambda order: order.created_at, default=None)


def _matches(order: _Order, receipt: str, amount_paise: int) -> bool:
    return (order.receipt, order.amount, order.currency) == (receipt, amount_paise, CURRENCY)


def _not_configured() -> ServiceUnavailableError:
    return ServiceUnavailableError("payments_not_configured", "Payments are not available.")
