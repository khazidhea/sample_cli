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
    supersedes: dict[str, str] = field(default_factory=dict)
    retries: list[Job] = field(default_factory=list)


async def decide(
    sessions: Sessions,
    payloads: tuple[dict, ...],
    force: bool = False,
) -> DedupPlan:
    """Split payloads into new operations and dedup skips.

    A hash that already succeeded is skipped and reported with its
    existing instance id. Only live (non-superseded) rows shield.
    ``force`` registers a new operation regardless; the matched live
    row is superseded at registration so later dedup answers from
    the new operation.
    """
    hashes = [payload_hash(payload) for payload in payloads]
    live = await _live_rows(sessions, hashes)
    plan = DedupPlan()
    for payload, digest in zip(payloads, hashes, strict=True):
        _decide_one(plan, payload, digest, live.get(digest), force)
    return plan


def _decide_one(
    plan: DedupPlan,
    payload: dict,
    digest: str,
    row: Job | None,
    force: bool,
) -> None:
    if force:
        plan.to_submit.append(payload)
        if row is not None:
            plan.supersedes[digest] = row.op_id
        return
    if row is None:
        plan.to_submit.append(payload)
        return
    if row.status == 'succeeded':
        plan.skips.append(Skip(
            name=row.name,
            hash=digest,
            instance_id=row.instance_id,
        ))
        return
    plan.retries.append(row)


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
