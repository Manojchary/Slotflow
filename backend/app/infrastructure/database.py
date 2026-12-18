"""Database engine, session lifecycle and the declarative base."""

from asyncio import Semaphore
from collections.abc import AsyncIterator, Iterator
from typing import Annotated

import psycopg
from fastapi import Depends, Request
from sqlalchemy import Engine, MetaData, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import DatabaseSettings

# Explicit names keep constraints predictable, so migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def build_engine(settings: DatabaseSettings, *, limit_statements: bool = True) -> Engine:
    """Migrations turn the statement limit off, because a large table can take minutes."""
    statement_timeout = settings.db_statement_timeout_ms if limit_statements else 0
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        # Error messages would otherwise include emails and password hashes.
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_seconds,
            "options": (
                "-c timezone=UTC -c idle_in_transaction_session_timeout=30000"
                f" -c lock_timeout={settings.db_lock_timeout_ms}"
                f" -c statement_timeout={statement_timeout}"
            ),
        },
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def build_session_limit(settings: DatabaseSettings) -> Semaphore:
    return Semaphore(settings.db_pool_size + settings.db_max_overflow)


async def _wait_for_connection(request: Request) -> AsyncIterator[None]:
    """Admit only as many requests as there are connections. The others wait here.

    Waiting inside the pool instead would block a worker thread. Enough waiting requests would
    then take every thread, and the requests that hold the connections could never finish.
    """
    limit: Semaphore = request.app.state.session_limit
    async with limit:
        yield


def get_db(
    request: Request, _: Annotated[None, Depends(_wait_for_connection)]
) -> Iterator[Session]:
    """Provide one session per request. Services decide when to commit."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    with session_factory() as session:
        yield session


def check_database(session: Session) -> None:
    """Raise if the database cannot answer a trivial query."""
    session.execute(text("SELECT 1"))


def violated_constraint(error: IntegrityError) -> str | None:
    """Name the broken constraint, so that services translate only the one they expect."""
    if isinstance(error.orig, psycopg.Error):
        return error.orig.diag.constraint_name
    return None
