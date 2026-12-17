"""A stand-in for Razorpay, so that tests never use the network or real keys.

It follows the documented behaviour: a second order with the same receipt is refused, and
webhooks are signed with HMAC-SHA256 over the raw body.
"""

import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import SecretStr

KEY_ID = "rzp_test_example"
KEY_SECRET = "test-only-key-secret"
WEBHOOK_SECRET = "test-only-webhook-secret"
RAZORPAY_SETTINGS = {
    "razorpay_key_id": KEY_ID,
    "razorpay_key_secret": SecretStr(KEY_SECRET),
    "razorpay_webhook_secret": SecretStr(WEBHOOK_SECRET),
}

Answer = Callable[[httpx.Request], httpx.Response]


class FakeRazorpay:
    def __init__(self) -> None:
        self.orders: list[dict[str, Any]] = []
        self.requests: list[httpx.Request] = []
        # Replaces the next answers. The order is still created when `loses_answer` is used.
        self.next_answers: list[Answer] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.next_answers:
            return self.next_answers.pop(0)(request)
        return self.behave(request)

    def behave(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            receipt = request.url.params["receipt"]
            found = [order for order in self.orders if order["receipt"] == receipt]
            return httpx.Response(200, json={"entity": "collection", "items": found})
        wanted = json.loads(request.content)
        if any(order["receipt"] == wanted["receipt"] for order in self.orders):
            return httpx.Response(400, json={"error": {"code": "BAD_REQUEST_ERROR"}})
        number = len(self.orders) + 1
        order = {**wanted, "id": f"order_{number}", "status": "created", "created_at": number}
        self.orders.append(order)
        return httpx.Response(200, json=order)

    def loses_answer(self, request: httpx.Request) -> httpx.Response:
        self.behave(request)
        raise httpx.ReadTimeout("no answer", request=request)


def is_down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no connection", request=request)


def is_broken(_: httpx.Request) -> httpx.Response:
    return httpx.Response(502, text="<html>Bad gateway</html>")


def captured_event(
    order_id: str | None,
    amount: int,
    *,
    payment_id: str = "pay_1",
    currency: str = "INR",
    event: str = "payment.captured",
    receipt: str | None = None,
) -> bytes:
    """The documented message, including customer details that must not be stored or logged."""
    payment = {
        "id": payment_id,
        "entity": "payment",
        "amount": amount,
        "currency": currency,
        "status": "captured",
        "order_id": order_id,
        "captured": True,
        "email": "payer@example.com",
        "contact": "+919999999999",
        "card": {"last4": "0153"},
    }
    payload: dict[str, Any] = {"payment": {"entity": payment}}
    if event == "order.paid":
        payload["order"] = {"entity": {"id": order_id, "amount": amount, "receipt": receipt}}
    # The spacing differs from Python's default, so a re-encoded body would not verify.
    return json.dumps({"event": event, "payload": payload}, indent=1).encode()


def signed_headers(
    body: bytes, event_id: str = "evt_1", secret: str = WEBHOOK_SECRET
) -> dict[str, str]:
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Razorpay-Signature": signature,
        "X-Razorpay-Event-Id": event_id,
    }
