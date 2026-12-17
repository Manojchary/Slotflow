"""Payments against real PostgreSQL, with a stand-in for Razorpay."""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.security import create_access_token
from app.domain.bookings import BookingStatus
from app.domain.payments import PaymentOutcome, PaymentStatus
from app.domain.users import Actor, Role
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.models import Booking, PaymentAttempt, PaymentEvent, Slot
from app.main import create_app
from app.repositories import payment_repository
from app.services import expiry_service
from tests.fake_razorpay import (
    KEY_ID,
    KEY_SECRET,
    RAZORPAY_SETTINGS,
    WEBHOOK_SECRET,
    FakeRazorpay,
    captured_event,
    is_broken,
    is_down,
    signed_headers,
)
from tests.integration.booking_helpers import PRICE, add_booking, add_slots, add_user, no_redis
from tests.integration.test_booking_concurrency import active_bookings, at_the_same_time

pytestmark = pytest.mark.integration

WEBHOOK = "/api/v1/payments/webhooks/razorpay"


@dataclass
class Shop:
    """One customer with a held slot, the API, and the stand-in for Razorpay."""

    api: TestClient
    razorpay: FakeRazorpay
    db: Session
    settings: Settings
    customer: Actor
    slot: Slot
    booking: Booking

    def as_user(self, actor: Actor) -> dict[str, str]:
        token = create_access_token(actor.id, self.settings)
        return {"Cookie": f"{ACCESS_COOKIE}={token}", CSRF_HEADER: "1"}

    def pay(self, actor: Actor | None = None) -> Response:
        response: Response = self.api.post(
            f"/api/v1/bookings/{self.booking.id}/payment",
            headers=self.as_user(actor or self.customer),
        )
        return response

    def payment(self, actor: Actor | None = None) -> Response:
        response: Response = self.api.get(
            f"/api/v1/bookings/{self.booking.id}/payment",
            headers=self.as_user(actor or self.customer),
        )
        return response

    def order(self) -> str:
        response = self.pay()
        assert response.status_code == 200, response.text
        return str(response.json()["order_id"])

    def deliver(self, body: bytes, event_id: str = "evt_1") -> Response:
        """Razorpay calls without a login or the CSRF header."""
        headers = signed_headers(body, event_id)
        response: Response = self.api.post(WEBHOOK, content=body, headers=headers)
        return response

    def end_hold(self) -> None:
        self.db.execute(
            text("UPDATE bookings SET expires_at = now() - interval '1 second' WHERE id = :id"),
            {"id": self.booking.id},
        )
        self.db.commit()

    def status(self) -> BookingStatus:
        self.db.refresh(self.booking)
        self.db.commit()
        return self.booking.status

    def attempt(self) -> PaymentAttempt:
        self.db.expire_all()
        attempt = self.db.scalars(select(PaymentAttempt)).one()
        self.db.commit()
        return attempt

    def events(self) -> list[PaymentEvent]:
        self.db.expire_all()
        events = list(self.db.scalars(select(PaymentEvent).order_by(PaymentEvent.id)))
        self.db.commit()
        return events


@pytest.fixture
def shop(settings: Settings, db: Session) -> Iterator[Shop]:
    settings = settings.model_copy(update=RAZORPAY_SETTINGS)
    razorpay = FakeRazorpay()
    customer = add_user(db, "customer")
    [slot] = add_slots(db)
    booking = add_booking(db, customer.id, slot, BookingStatus.HELD)
    app = create_app(settings, razorpay.transport)
    with TestClient(app, raise_server_exceptions=False) as api:
        yield Shop(api, razorpay, db, settings, customer, slot, booking)


# Starting a payment


def test_an_order_is_created_from_the_booking_and_only_public_fields_are_returned(
    shop: Shop,
) -> None:
    response = shop.pay()

    assert response.status_code == 200
    assert response.json() == {
        "key_id": KEY_ID,
        "order_id": "order_1",
        "amount_paise": PRICE,
        "currency": "INR",
        "expires_at": shop.booking.expires_at.isoformat().replace("+00:00", "Z"),
    }
    assert KEY_SECRET not in response.text
    attempt = shop.attempt()
    assert (attempt.booking_id, attempt.status) == (shop.booking.id, PaymentStatus.OPEN)
    [order] = shop.razorpay.orders
    assert (order["amount"], order["currency"]) == (PRICE, "INR")
    assert order["receipt"] == attempt.id.hex


def test_starting_again_returns_the_same_order(shop: Shop) -> None:
    assert shop.order() == shop.order()
    assert len(shop.razorpay.requests) == 1


def test_simultaneous_starts_share_one_order(shop: Shop) -> None:
    responses = at_the_same_time(8, lambda _: shop.pay())

    assert {response.status_code for response in responses} == {200}
    assert {response.json()["order_id"] for response in responses} == {"order_1"}
    assert len(shop.razorpay.orders) == 1
    assert shop.attempt().status is PaymentStatus.OPEN


@pytest.mark.parametrize("failure", [is_down, is_broken])
def test_a_failed_order_leaves_the_hold_and_can_be_tried_again(shop: Shop, failure: object) -> None:
    shop.razorpay.next_answers = [failure]  # type: ignore[list-item]
    response = shop.pay()

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "payment_provider_unavailable"
    assert shop.attempt().status is PaymentStatus.FAILED
    assert shop.status() is BookingStatus.HELD

    assert shop.order() == "order_1"
    assert shop.attempt().status is PaymentStatus.OPEN


def test_an_order_whose_answer_was_lost_is_found_instead_of_created_twice(shop: Shop) -> None:
    shop.razorpay.next_answers = [shop.razorpay.loses_answer]
    assert shop.pay().status_code == 503

    assert shop.order() == "order_1"
    assert len(shop.razorpay.orders) == 1


def test_other_people_cannot_pay_for_or_see_the_booking(shop: Shop) -> None:
    stranger = add_user(shop.db, "stranger")
    admin = add_user(shop.db, "admin", Role.ADMIN)
    assert shop.pay(stranger).status_code == 404
    assert shop.pay(admin).status_code == 404
    assert shop.api.post(f"/api/v1/bookings/{shop.booking.id}/payment").status_code in {401, 403}
    assert shop.razorpay.requests == []

    shop.order()
    assert shop.payment(stranger).status_code == 404
    assert shop.payment(admin).json() == {"status": "open", "amount_paise": PRICE}


def test_an_ended_hold_cannot_be_paid(shop: Shop) -> None:
    shop.end_hold()
    response = shop.pay()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "hold_expired"
    assert shop.razorpay.requests == []


def test_an_order_is_not_offered_if_the_hold_ended_while_it_was_created(shop: Shop) -> None:
    def slow(request: object) -> Response:
        shop.end_hold()
        return shop.razorpay.behave(request)  # type: ignore[arg-type]

    shop.razorpay.next_answers = [slow]
    assert shop.pay().status_code == 409
    # It is still saved, so that a payment for it would be recognised.
    assert shop.attempt().provider_order_id == "order_1"


def test_payments_are_refused_clearly_when_not_configured(
    client: TestClient, db: Session, settings: Settings
) -> None:
    customer = add_user(db, "customer")
    [slot] = add_slots(db)
    booking = add_booking(db, customer.id, slot, BookingStatus.HELD)
    client.cookies.set(ACCESS_COOKIE, create_access_token(customer.id, settings))

    started = client.post(f"/api/v1/bookings/{booking.id}/payment")
    body = captured_event("order_1", PRICE)
    delivered = client.post(WEBHOOK, content=body, headers=signed_headers(body))

    for response in (started, delivered):
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "payments_not_configured"


# Webhooks


def test_a_verified_payment_confirms_the_booking_without_the_browser(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The customer closes the browser after paying. Nothing but the webhook arrives."""
    forgotten: list[object] = []
    monkeypatch.setattr(
        AvailabilityCache, "forget", lambda _, resource_id, dates: forgotten.append(resource_id)
    )
    order_id = shop.order()
    response = shop.deliver(captured_event(order_id, PRICE))

    assert response.status_code == 200
    assert shop.status() is BookingStatus.CONFIRMED
    attempt = shop.attempt()
    assert (attempt.status, attempt.provider_payment_id) == (PaymentStatus.PAID, "pay_1")
    [event] = shop.events()
    assert (event.provider_event_id, event.outcome) == ("evt_1", PaymentOutcome.CONFIRMED)
    assert event.payment_attempt_id == attempt.id
    assert event.processed_at is not None
    assert shop.payment().json()["status"] == "paid"
    assert forgotten == [shop.slot.resource_id]


def test_nothing_is_confirmed_before_the_webhook(shop: Shop) -> None:
    shop.order()
    assert shop.payment().json()["status"] == "open"
    assert shop.status() is BookingStatus.HELD


@pytest.mark.parametrize("problem", ["wrong secret", "api key secret", "changed body", "empty"])
def test_an_invalid_signature_changes_nothing(shop: Shop, problem: str) -> None:
    body = captured_event(shop.order(), PRICE)
    headers = signed_headers(body)
    if problem == "wrong secret":
        headers = signed_headers(body, secret="something-else")
    elif problem == "api key secret":
        headers = signed_headers(body, secret=KEY_SECRET)
    elif problem == "changed body":
        body += b" "
    else:
        headers["X-Razorpay-Signature"] = ""
    response = shop.api.post(WEBHOOK, content=body, headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_signature"
    assert shop.events() == []
    assert shop.status() is BookingStatus.HELD
    assert shop.attempt().status is PaymentStatus.OPEN


@pytest.mark.parametrize("missing", ["X-Razorpay-Signature", "X-Razorpay-Event-Id"])
def test_a_webhook_without_its_headers_is_refused(shop: Shop, missing: str) -> None:
    body = captured_event(shop.order(), PRICE)
    headers = signed_headers(body)
    del headers[missing]
    assert shop.api.post(WEBHOOK, content=body, headers=headers).status_code == 400
    assert shop.events() == []


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", b'{"event": "payment.captured", "payload": {}}'],
)
def test_signed_content_that_is_not_understood_is_refused(shop: Shop, body: bytes) -> None:
    assert shop.deliver(body).status_code == 400
    assert shop.events() == []


def test_an_oversized_webhook_is_refused(shop: Shop) -> None:
    assert shop.deliver(b" " * 300_000).status_code == 413


def test_repeated_deliveries_have_one_effect(shop: Shop) -> None:
    body = captured_event(shop.order(), PRICE)
    responses = [shop.deliver(body) for _ in range(3)]

    assert [response.status_code for response in responses] == [200, 200, 200]
    [event] = shop.events()
    assert event.outcome is PaymentOutcome.CONFIRMED


def test_a_repeated_delivery_does_not_confirm_a_cancelled_booking_again(shop: Shop) -> None:
    body = captured_event(shop.order(), PRICE)
    shop.deliver(body)
    cancelled = shop.api.post(
        f"/api/v1/bookings/{shop.booking.id}/cancel", headers=shop.as_user(shop.customer)
    )
    assert cancelled.status_code == 200

    assert shop.deliver(body).status_code == 200
    assert shop.deliver(body, "evt_with_a_new_id").status_code == 200
    assert shop.status() is BookingStatus.CANCELLED


def test_simultaneous_deliveries_have_one_effect(shop: Shop) -> None:
    order_id = shop.order()
    captured = captured_event(order_id, PRICE)
    paid = captured_event(
        order_id, PRICE, event="order.paid", receipt=shop.razorpay.orders[0]["receipt"]
    )

    def deliver(index: int) -> int:
        if index % 2:
            return shop.deliver(captured, "evt_captured").status_code
        return shop.deliver(paid, "evt_paid").status_code

    assert set(at_the_same_time(10, deliver)) == {200}
    outcomes = sorted(event.outcome or "" for event in shop.events())
    assert outcomes == [PaymentOutcome.ALREADY_RECORDED, PaymentOutcome.CONFIRMED]
    assert shop.status() is BookingStatus.CONFIRMED


def test_processing_that_failed_is_finished_by_the_next_delivery(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = captured_event(shop.order(), PRICE)
    with monkeypatch.context() as patch:

        def fail(*_: object) -> None:
            raise RuntimeError("stopped halfway")

        patch.setattr(payment_repository, "lock_attempt_of_order", fail)
        assert shop.deliver(body).status_code == 500

    [event] = shop.events()
    assert (event.outcome, event.processed_at) == (None, None)
    assert shop.status() is BookingStatus.HELD

    assert shop.deliver(body).status_code == 200
    [event] = shop.events()
    assert event.outcome is PaymentOutcome.CONFIRMED
    assert shop.status() is BookingStatus.CONFIRMED


def test_a_late_payment_never_takes_the_slot_from_someone_else(shop: Shop) -> None:
    order_id = shop.order()
    shop.end_hold()
    other = add_user(shop.db, "other")
    hold = shop.api.post(
        "/api/v1/bookings/holds",
        json={"slot_id": str(shop.slot.id)},
        headers={**shop.as_user(other), "Idempotency-Key": str(uuid4())},
    )
    assert hold.status_code == 201

    assert shop.deliver(captured_event(order_id, PRICE)).status_code == 200
    assert shop.status() is BookingStatus.EXPIRED
    assert shop.events()[0].outcome is PaymentOutcome.LATE_PAYMENT
    attempt = shop.attempt()
    assert (attempt.status, attempt.provider_payment_id) == (PaymentStatus.NEEDS_REVIEW, "pay_1")
    others = shop.db.get_one(Booking, hold.json()["id"])
    assert others.status is BookingStatus.HELD
    assert active_bookings(shop.db, shop.slot) == 1


def test_a_late_payment_is_not_confirmed_even_if_the_slot_is_still_free(shop: Shop) -> None:
    order_id = shop.order()
    shop.end_hold()  # No cleanup has run, so the row still says held.
    assert shop.deliver(captured_event(order_id, PRICE)).status_code == 200
    assert shop.status() is not BookingStatus.CONFIRMED
    assert shop.payment().json()["status"] == "needs_review"


def test_a_payment_and_the_expiry_of_its_hold_cannot_both_win(shop: Shop) -> None:
    order_id = shop.order()
    shop.end_hold()
    cache, _ = no_redis()

    def act(index: int) -> None:
        if index:
            shop.deliver(captured_event(order_id, PRICE))
        else:
            with shop.api.app.state.session_factory() as session:  # type: ignore[attr-defined]
                expiry_service.expire_hold(session, cache, shop.booking.id)

    at_the_same_time(2, act)
    assert shop.status() is BookingStatus.EXPIRED
    assert shop.attempt().status is PaymentStatus.NEEDS_REVIEW


@pytest.mark.parametrize(
    ("amount", "currency"), [(PRICE - 1, "INR"), (PRICE + 1, "INR"), (PRICE, "USD")]
)
def test_a_different_amount_is_not_accepted(shop: Shop, amount: int, currency: str) -> None:
    body = captured_event(shop.order(), amount, currency=currency)
    assert shop.deliver(body).status_code == 200
    [event] = shop.events()
    assert (event.outcome, event.amount_paise) == (PaymentOutcome.AMOUNT_MISMATCH, amount)
    assert shop.status() is BookingStatus.HELD
    assert shop.payment().json()["status"] == "needs_review"
    assert shop.pay().json()["error"]["code"] == "payment_under_review"


def test_an_order_that_names_another_booking_is_not_accepted(shop: Shop) -> None:
    body = captured_event(shop.order(), PRICE, event="order.paid", receipt=uuid4().hex)
    assert shop.deliver(body).status_code == 200
    assert shop.events()[0].outcome is PaymentOutcome.BOOKING_MISMATCH
    assert shop.status() is BookingStatus.HELD


@pytest.mark.parametrize("order_id", ["order_unknown", None])
def test_a_payment_for_an_unknown_order_is_recorded_for_review(
    shop: Shop, order_id: str | None
) -> None:
    shop.order()
    assert shop.deliver(captured_event(order_id, PRICE)).status_code == 200
    assert shop.events()[0].outcome is PaymentOutcome.UNKNOWN_ORDER
    assert shop.status() is BookingStatus.HELD


def test_a_second_payment_for_the_same_order_is_recorded_for_review(shop: Shop) -> None:
    order_id = shop.order()
    shop.deliver(captured_event(order_id, PRICE))
    shop.deliver(captured_event(order_id, PRICE, payment_id="pay_2"), "evt_2")
    assert [event.outcome for event in shop.events()] == [
        PaymentOutcome.CONFIRMED,
        PaymentOutcome.EXTRA_PAYMENT,
    ]
    assert shop.attempt().provider_payment_id == "pay_1"


def test_other_events_are_recorded_and_ignored(shop: Shop) -> None:
    shop.order()
    body = captured_event("order_1", PRICE, event="payment.failed")
    assert shop.deliver(body).status_code == 200
    assert shop.events()[0].outcome is PaymentOutcome.IGNORED
    assert shop.status() is BookingStatus.HELD


def test_logs_and_the_ledger_hold_no_secrets_or_customer_details(
    shop: Shop, caplog: pytest.LogCaptureFixture
) -> None:
    logging.getLogger().addHandler(caplog.handler)
    try:
        shop.razorpay.next_answers = [is_broken]
        shop.pay()
        order_id = shop.order()
        shop.deliver(captured_event(order_id, PRICE + 1))
        shop.deliver(b'{"event": "payment.captured", "payload": {"payment": "payer@example.com"}}')
        shop.api.post(WEBHOOK, content=b"{}", headers=signed_headers(b"{}", secret="no"))
    finally:
        logging.getLogger().removeHandler(caplog.handler)

    assert "amount_mismatch" in caplog.text
    ledger = shop.db.scalar(select(func.json_agg(text("payment_events"))).select_from(PaymentEvent))
    for private in (KEY_SECRET, WEBHOOK_SECRET, "payer@example.com", "+919999999999", "0153"):
        assert private not in caplog.text
        assert private not in str(ledger)


def test_the_expiry_job_leaves_a_paid_booking_alone(shop: Shop) -> None:
    shop.deliver(captured_event(shop.order(), PRICE))
    shop.end_hold()
    cache, _ = no_redis()
    expiry_service.expire_hold(shop.db, cache, shop.booking.id)
    assert shop.status() is BookingStatus.CONFIRMED
