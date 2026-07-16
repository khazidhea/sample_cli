from sqlalchemy import update

from automation_cli.state.engine import Sessions
from automation_cli.state.models import Run


async def insert(sessions: Sessions, run: Run) -> None:
    async with sessions() as session, session.begin():
        session.add(run)


async def finalize(
    sessions: Sessions,
    run_id: str,
    finished_at: str,
    exit_code: int,
) -> None:
    """The process's last write: stamp finished_at and exit_code."""
    async with sessions() as session, session.begin():
        await session.execute(
            update(Run)
            .where(Run.run_id == run_id)
            .values(finished_at=finished_at, exit_code=exit_code),
        )
