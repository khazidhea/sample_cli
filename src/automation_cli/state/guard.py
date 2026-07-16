import asyncio
from pathlib import Path

import typer
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from automation_cli.core.endpoint import normalize
from automation_cli.state.engine import EngineLease, sessions_for
from automation_cli.state.models import Meta

_USAGE_EXIT = 2


async def ensure_endpoint_matches(state_file: Path, endpoint: str) -> None:
    """Refuse a state file created against a different endpoint.

    Dedup identity is per service — one db must never wrongly
    "skip" a job meant for a different endpoint. The check reads
    meta through a read-only engine and writes nothing.
    """
    file_exists = await asyncio.to_thread(state_file.exists)
    if not file_exists:
        return
    meta = await _read_meta(state_file)
    if meta is None:
        return
    if meta.endpoint != normalize(endpoint):
        typer.echo(
            f'error: state file {state_file} was created against '
            f'{meta.endpoint} — refusing endpoint {endpoint} '
            '(exit 2; nothing written)',
            err=True,
        )
        raise typer.Exit(_USAGE_EXIT)


async def _read_meta(state_file: Path) -> Meta | None:
    """A concurrent first run may still be mid-DDL: no meta yet."""
    async with EngineLease(state_file, read_only=True) as engine:
        async with sessions_for(engine)() as session:
            try:
                return await session.scalar(select(Meta))
            except OperationalError:
                return None
