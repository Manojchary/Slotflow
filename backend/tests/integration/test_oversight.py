"""What owners see of their venue's bookings, and what administrators see of the platform."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.domain.bookings import BookingStatus
from app.domain.payments import PaymentOutcome, PaymentStatus
from app.domain.users import Role
from app.infrastructure.models import PaymentAttempt, PaymentEvent, User
from tests.integration.booking_helpers import PRICE, add_booking, add_slots, add_user
from tests.integration.conftest import LogIn

pytestmark = pytest.mark.integration

ADMIN_LISTS = ["/api/v1/admin/users", "/api/v1/admin/venues", "/api/v1/admin/payments-to-review"]


def test_owners_see_relevant_bookings_of_their_own_venue(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    log_in("owner", Role.OWNER)
    owner = db.query(User).filter_by(email="owner@example.com").one()
    customer = add_user(db, "customer")
    slots = add_slots(db, count=4)
    venue = slots[0].resource.venue
    venue.owner_id = owner.id
    db.commit()
    add_booking(db, customer.id, slots[0], BookingStatus.CONFIRMED)
    add_booking(db, customer.id, slots[1], BookingStatus.HELD)
    add_booking(db, customer.id, slots[2], BookingStatus.HELD, expires_in=timedelta(seconds=-1))
    add_booking(db, customer.id, slots[3], BookingStatus.CANCELLED)
    [elsewhere] = add_slots(db)
    add_booking(db, customer.id, elsewhere, BookingStatus.CONFIRMED)

    url = f"/api/v1/owner/venues/{venue.id}/bookings"
    page = client.get(url).json()
    assert page["total"] == 3
    assert [item["status"] for item in page["items"]] == ["confirmed", "held", "cancelled"]
    assert {item["customer_email"] for item in page["items"]} == {"customer@example.com"}
    assert client.get(f"{url}?past=true").json() == {"items": [], "total": 0}
    second = client.get(f"{url}?limit=1&offset=1").json()
    assert (second["total"], second["items"][0]["status"]) == (3, "held")

    assert (
        client.get(f"/api/v1/owner/venues/{elsewhere.resource.venue_id}/bookings").status_code
        == 403
    )
    log_in("admin", Role.ADMIN)
    assert client.get(url).json()["total"] == 3
    log_in("customer", Role.CUSTOMER)
    assert client.get(url).status_code == 403


def test_past_bookings_are_separate(client: TestClient, db: Session, log_in: LogIn) -> None:
    slots = add_slots(db, count=3, starts_in=timedelta(hours=-5))
    customer = add_user(db, "customer")
    for slot in slots:
        add_booking(db, customer.id, slot, BookingStatus.CONFIRMED)
    log_in("admin", Role.ADMIN)
    url = f"/api/v1/owner/venues/{slots[0].resource.venue_id}/bookings"
    assert client.get(url).json()["total"] == 0
    past = client.get(f"{url}?past=true").json()["items"]
    assert [item["slot_id"] for item in past] == [str(slot.id) for slot in reversed(slots)]


@pytest.mark.parametrize("url", ADMIN_LISTS)
def test_only_administrators_see_platform_lists(
    client: TestClient, log_in: LogIn, url: str
) -> None:
    assert client.get(url).status_code == 401
    for name, role in (("customer", Role.CUSTOMER), ("owner", Role.OWNER)):
        log_in(name, role)
        assert client.get(url).status_code == 403
    log_in("admin", Role.ADMIN)
    assert client.get(url).status_code == 200


def test_administrators_search_users_by_email(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    for name in ("asha", "ravi", "a_b"):
        add_user(db, name)
    log_in("admin", Role.ADMIN)
    everyone = client.get("/api/v1/admin/users").json()
    assert everyone["total"] == 4
    assert "password_hash" not in everyone["items"][0]

    def found(text: str) -> list[str]:
        items = client.get("/api/v1/admin/users", params={"email": text}).json()["items"]
        return [item["email"] for item in items]

    assert found("ASHA") == ["asha@example.com"]
    assert found("_") == ["a_b@example.com"]  # Not a wildcard.


def test_administrators_see_hidden_venues_and_their_owners(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    venue = add_slots(db)[0].resource.venue
    owner = db.get_one(User, venue.owner_id)
    log_in("admin", Role.ADMIN)
    client.put(
        f"/api/v1/owner/venues/{venue.id}",
        json={"name": venue.name, "address": venue.address, "status": "inactive"},
    )
    [item] = client.get("/api/v1/admin/venues").json()["items"]
    assert (item["status"], item["owner_email"]) == ("inactive", owner.email)


def test_administrators_see_payments_that_need_a_decision(
    client: TestClient, db: Session, log_in: LogIn
) -> None:
    customer = add_user(db, "customer")
    [slot] = add_slots(db)
    booking = add_booking(db, customer.id, slot, BookingStatus.EXPIRED)
    attempt = PaymentAttempt(
        booking_id=booking.id,
        amount_paise=PRICE,
        status=PaymentStatus.NEEDS_REVIEW,
        provider_order_id="order_1",
    )
    db.add(attempt)
    db.flush()
    outcomes = [PaymentOutcome.CONFIRMED, PaymentOutcome.LATE_PAYMENT, PaymentOutcome.UNKNOWN_ORDER]
    for number, outcome in enumerate(outcomes):
        known = outcome is not PaymentOutcome.UNKNOWN_ORDER
        db.add(
            PaymentEvent(
                provider_event_id=f"evt_{number}",
                event_type="payment.captured",
                payment_attempt_id=attempt.id if known else None,
                amount_paise=PRICE,
                outcome=outcome,
                processed_at=booking.created_at,
            )
        )
        db.commit()

    log_in("admin", Role.ADMIN)
    page = client.get("/api/v1/admin/payments-to-review").json()
    assert page["total"] == 2
    unknown, late = page["items"]
    assert (unknown["outcome"], unknown["booking_id"]) == ("unknown_order", None)
    assert (late["booking_id"], late["customer_email"]) == (
        str(booking.id),
        "customer@example.com",
    )
