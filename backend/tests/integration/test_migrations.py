import pytest
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from tests.integration.conftest import ALEMBIC_INI

pytestmark = pytest.mark.integration


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_migrations_apply_to_an_empty_database_and_roll_back(empty_database: Engine) -> None:
    config = Config(str(ALEMBIC_INI))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert current_revision(empty_database) is None

    command.upgrade(config, "head")
    assert current_revision(empty_database) == head

    command.downgrade(config, "base")
    assert current_revision(empty_database) is None

    command.upgrade(config, "head")
    command.check(config)


def test_each_migration_applies_on_top_of_the_previous_one(empty_database: Engine) -> None:
    config = Config(str(ALEMBIC_INI))
    revisions = list(ScriptDirectory.from_config(config).walk_revisions())
    for script in reversed(revisions):
        command.upgrade(config, script.revision)
        assert current_revision(empty_database) == script.revision
