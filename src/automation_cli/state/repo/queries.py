from sqlalchemy import or_, select

from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


async def find_operations(sessions: Sessions, selector: str) -> list[Job]:
    """Match operations by name, payload hash, key, or op id.

    A name can match several operations — all are returned, newest
    first; key and op id always address exactly one.
    """
    async with sessions() as session:
        rows = await session.scalars(
            select(Job)
            .where(or_(
                Job.name == selector,
                Job.hash == selector,
                Job.key == selector,
                Job.op_id == selector,
            ))
            .order_by(Job.updated_at.desc(), Job.op_id.desc()),
        )
        return list(rows)


async def history_of(sessions: Sessions, op_ids: list[str]) -> list[Event]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Event)
            .where(Event.op_id.in_(op_ids))
            .order_by(Event.event_id),
        )
        return list(rows)
