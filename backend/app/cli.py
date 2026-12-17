"""Maintenance commands, run by someone with access to the server.

Example: `python -m app.cli set-role person@example.com admin`
"""

import argparse
import sys

from app.core.config import DatabaseSettings
from app.core.logging import configure_logging
from app.domain.errors import DomainError
from app.domain.users import Role
from app.infrastructure.database import build_engine, build_session_factory
from app.services import auth_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    set_role = commands.add_parser("set-role", help="change the role of a registered user")
    set_role.add_argument("email")
    set_role.add_argument("role", choices=[role.value for role in Role])
    args = parser.parse_args(argv)

    configure_logging("INFO")
    engine = build_engine(DatabaseSettings())
    try:
        with build_session_factory(engine)() as db:
            auth_service.set_role(db, email=args.email, role=Role(args.role))
    except DomainError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"{args.email} is now: {args.role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
