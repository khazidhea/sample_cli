from dataclasses import dataclass, field

from sqlalchemy import select

from automation_cli.core.hashing import payload_hash
from automation_cli.state.engine import Sessions
from automation_cli.state.models import Job


@dataclass(frozen=True)
class Skip:
    name: str
    hash: str
    instance_id: str | None


@dataclass
class DedupPlan:
    """What to do with each incoming payload, by its matched row."""

    to_submit: list[dict] = field(default_factory=list)
    skips: list[Skip] = field(default_factory=list)


async def decide(sessions: Sessions, payloads: tuple[dict, ...]) -> DedupPlan:
    """Split payloads into new operations and dedup skips.

    A hash that already succeeded is skipped and reported with its
    existing instance id. Only live (non-superseded) rows shield.
    """
    hashes = [payload_hash(payload) for payload in payloads]
    live = await _live_rows(sessions, hashes)
    plan = DedupPlan()
    for payload, digest in zip(payloads, hashes, strict=True):
        row = live.get(digest)
        if row is not None and row.status == 'succeeded':
            plan.skips.append(Skip(
                name=row.name,
                hash=digest,
                instance_id=row.instance_id,
            ))
        else:
            plan.to_submit.append(payload)
    return plan


async def _live_rows(
    sessions: Sessions,
    hashes: list[str],
) -> dict[str, Job]:
    async with sessions() as session:
        rows = await session.scalars(
            select(Job)
            .where(Job.hash.in_(hashes))
            .where(Job.superseded_by.is_(None)),
        )
        return {row.hash: row for row in rows}
