from dataclasses import dataclass, field

from sqlalchemy import update

from automation_cli.state.engine import Sessions
from automation_cli.state.models import Event, Job


@dataclass(frozen=True)
class Change:
    """One durable transition: journal event plus snapshot update."""

    run_id: str
    op_id: str
    event: str
    from_status: str | None
    to_status: str
    ts: str
    detail: str | None = None
    fields: dict = field(default_factory=dict)
    count_attempt: bool = False


async def apply(sessions: Sessions, change: Change) -> None:
    """Append the journal event and update the snapshot in one tx."""
    async with sessions() as session, session.begin():
        session.add(Event(
            run_id=change.run_id,
            op_id=change.op_id,
            ts=change.ts,
            event=change.event,
            from_status=change.from_status,
            to_status=change.to_status,
            detail=change.detail,
        ))
        await session.execute(
            update(Job)
            .where(Job.op_id == change.op_id)
            .values(**_snapshot_values(change)),
        )


def _snapshot_values(change: Change) -> dict:
    values = {
        'status': change.to_status,
        'updated_at': change.ts,
        **change.fields,
    }
    if change.count_attempt:
        values['attempts'] = Job.attempts + 1
    return values
