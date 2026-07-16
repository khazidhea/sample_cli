import asyncio

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from automation_cli.state.engine import Sessions
from automation_cli.state.models import SCHEMA_VERSION, Base, Meta

_DDL_RACE_ATTEMPTS = 5
_DDL_RACE_PAUSE = 0.05


async def ensure(
    engine: AsyncEngine,
    sessions: Sessions,
    endpoint: str,
    now: str,
) -> None:
    """Create the four tables and seed the one-row meta on first run.

    Two processes may race the DDL (S16): the loser sees a
    half-created schema mid-flight, so the whole step retries
    until the winner's tables are all in place.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            await _create_and_seed(engine, sessions, endpoint, now)
        except OperationalError:
            if attempt >= _DDL_RACE_ATTEMPTS:
                raise
            await asyncio.sleep(_DDL_RACE_PAUSE * attempt)
            continue
        return


async def _create_and_seed(
    engine: AsyncEngine,
    sessions: Sessions,
    endpoint: str,
    now: str,
) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session, session.begin():
        await session.execute(
            sqlite_insert(Meta)
            .values(
                id=1,
                schema_version=SCHEMA_VERSION,
                endpoint=endpoint,
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=['id']),
        )
