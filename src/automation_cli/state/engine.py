from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

_BUSY_TIMEOUT_MS = 5000

Sessions = async_sessionmaker[AsyncSession]


@dataclass
class EngineLease:
    """Async context manager owning an engine's lifecycle."""

    state_file: Path
    read_only: bool = False

    async def __aenter__(self) -> AsyncEngine:
        opener = open_ro if self.read_only else open_rw
        self.engine = opener(self.state_file)
        return self.engine

    async def __aexit__(self, *exc_info) -> None:
        await self.engine.dispose()


def open_rw(state_file: Path) -> AsyncEngine:
    """Open the state file for writing: WAL, busy timeout, immediate tx."""
    engine = create_async_engine(f'sqlite+aiosqlite:///{state_file}')
    event.listens_for(engine.sync_engine, 'connect')(_configure)
    event.listens_for(engine.sync_engine, 'begin')(_begin_immediate)
    return engine


def open_ro(state_file: Path) -> AsyncEngine:
    """Open the state file physically read-only: mode=ro URI.

    Reads leave no trace — this engine cannot write, which proves
    the contract instead of promising it.
    """
    uri = f'sqlite+aiosqlite:///file:{state_file}?mode=ro&uri=true'
    return create_async_engine(uri)


def sessions_for(engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(engine, expire_on_commit=False)


def _configure(dbapi_connection, _record) -> None:
    dbapi_connection.isolation_level = None
    cursor = dbapi_connection.cursor()
    cursor.execute('PRAGMA journal_mode=WAL')
    cursor.execute(f'PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}')
    cursor.close()


def _begin_immediate(connection) -> None:
    connection.exec_driver_sql('BEGIN IMMEDIATE')
