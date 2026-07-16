from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from automation_cli.state.engine import Sessions
from automation_cli.state.models import SCHEMA_VERSION, Base, Meta


async def ensure(
    engine: AsyncEngine,
    sessions: Sessions,
    endpoint: str,
    now: str,
) -> None:
    """Create the four tables and seed the one-row meta on first run."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session, session.begin():
        existing = await session.scalar(select(Meta))
        if existing is None:
            session.add(Meta(
                id=1,
                schema_version=SCHEMA_VERSION,
                endpoint=endpoint,
                created_at=now,
            ))
