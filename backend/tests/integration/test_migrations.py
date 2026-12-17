from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

pytestmark = pytest.mark.integration

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_migrations_apply_to_an_empty_database_and_roll_back(engine: Engine) -> None:
    config = Config(str(ALEMBIC_INI))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert current_revision(engine) is None

    command.upgrade(config, "head")
    assert current_revision(engine) == head

    command.downgrade(config, "base")
    assert current_revision(engine) is None

    command.upgrade(config, "head")
    command.check(config)
