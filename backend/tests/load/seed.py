"""Fill an empty database for load tests, through the same code that the app uses.

The result is the same every time, apart from the dates, which start tomorrow.
"""

import json
import random
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import insert, select

from app.core.config import get_settings
from app.core.security import create_access_token
from app.domain.bookings import BookingStatus
from app.domain.schedules import OpeningPeriod, local_date
from app.domain.users import Role
from app.infrastructure.availability_cache import AvailabilityCache
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import Booking, Resource, Slot, User, Venue
from app.infrastructure.redis import RedisGuard
from app.services import schedule_service

VENUES = 50
RESOURCES_PER_VENUE = 4
CUSTOMERS = 100
BOOKED_SHARE = 0.3
# Read dates and hold slots on different days, so that the two tests do not affect each other.
READ_DAYS = range(1, 15)
HOLD_DAY = 20
HOLD_ROUNDS = 5
ZONE = "Asia/Kolkata"
PRICE = 50_000


def main(target: Path) -> None:
    settings = get_settings()
    engine = build_engine(settings)
    chance = random.Random(8)  # noqa: S311 - not used for security
    cache = AvailabilityCache(settings, RedisGuard())
    week = [OpeningPeriod(day, time(6), time(22)) for day in range(7)]
    with build_session_factory(engine)() as db:
        owner = User(email="owner@example.com", password_hash="unused", role=Role.OWNER)
        customers = [
            User(email=f"customer{number}@example.com", password_hash="unused", role=Role.CUSTOMER)
            for number in range(CUSTOMERS)
        ]
        db.add_all([owner, *customers])
        db.flush()
        resources = [
            Resource(
                venue=venue, name=f"Court {n}", duration_minutes=60, capacity=4, price_paise=PRICE
            )
            for venue in [
                Venue(owner_id=owner.id, name=f"Venue {n}", address="MG Road", timezone=ZONE)
                for n in range(VENUES)
            ]
            for n in range(RESOURCES_PER_VENUE)
        ]
        db.add_all(resources)
        db.commit()
        for resource in resources:
            schedule_service.set_opening_hours(db, owner.actor, cache, resource.id, week)

        today = local_date(datetime.now(UTC), ZONE)
        slots = db.scalars(select(Slot).order_by(Slot.resource_id, Slot.starts_at)).all()
        hold_day = today + timedelta(days=HOLD_DAY)
        to_hold = [slot for slot in slots if local_date(slot.starts_at, ZONE) == hold_day]
        to_hold = to_hold[:HOLD_ROUNDS]
        booked = [slot for slot in slots if slot not in to_hold and chance.random() < BOOKED_SHARE]
        db.execute(
            insert(Booking),
            [
                {
                    "user_id": chance.choice(customers).id,
                    "slot_id": slot.id,
                    "status": BookingStatus.CONFIRMED,
                    "expires_at": slot.starts_at,
                    "amount_paise": PRICE,
                }
                for slot in booked
            ],
        )
        db.commit()
        target.write_text(
            json.dumps(
                {
                    "resources": [str(resource.id) for resource in resources],
                    "dates": [str(today + timedelta(days=day)) for day in READ_DAYS],
                    "slots_to_hold": [str(slot.id) for slot in to_hold],
                    "tokens": [create_access_token(user.id, settings) for user in customers],
                }
            )
        )
        print(f"{len(resources)} resources, {len(slots)} slots, {len(booked)} bookings")
        # Planner statistics must not depend on when autovacuum happens to run.
        db.connection(execution_options={"isolation_level": "AUTOCOMMIT"}).exec_driver_sql(
            "VACUUM ANALYZE"
        )
    cache.close()
    engine.dispose()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
