"""The real API for browser tests, with a stand-in for Razorpay and accounts to log in with.

Only `docker-compose.e2e.yml` starts this, on a database that disappears afterwards.
"""

from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.users import Role
from app.infrastructure.database import build_engine, build_session_factory
from app.infrastructure.models import User
from app.main import create_app
from tests.fake_razorpay import RAZORPAY_SETTINGS, FakeRazorpay

PASSWORD = "e2e-only-password"

settings = get_settings().model_copy(update=RAZORPAY_SETTINGS)


def _add_accounts() -> None:
    engine = build_engine(settings)
    with build_session_factory(engine)() as db:
        for role in (Role.OWNER, Role.ADMIN):
            email = f"{role.value}@example.com"
            db.add(User(email=email, password_hash=hash_password(PASSWORD), role=role))
        db.commit()
    engine.dispose()


_add_accounts()
app = create_app(settings, FakeRazorpay().transport)
