import asyncio
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text

from testoriumz.config import Settings
from testoriumz.db.all_models import Base
from testoriumz.db.session import make_engine

pytestmark = pytest.mark.live


def _schema_diff(settings: Settings) -> list[Any]:
    def compare(conn: Connection) -> list[Any]:
        return list(compare_metadata(MigrationContext.configure(conn), Base.metadata))

    async def run() -> list[Any]:
        engine = make_engine(settings, null_pool=True)
        async with engine.connect() as conn:
            diff = await conn.run_sync(compare)
            has_vector = (
                await conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
            ).scalar()
        await engine.dispose()
        assert has_vector == 1
        return diff

    return asyncio.run(run())


@pytest.mark.usefixtures("clean_database")
def test_upgrade_downgrade_upgrade_on_an_empty_database(
    alembic_config: Config, live_settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    assert _schema_diff(live_settings) == []
