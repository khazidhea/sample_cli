from dataclasses import dataclass

from automation_cli.state.engine import Sessions
from automation_cli.state.models import Job
from automation_cli.state.repo import queries


@dataclass(frozen=True)
class RunReport:
    """What a write run has to show for itself.

    summary is the machine contract — the counters that pick the
    exit code and the --output json body. driven and skips carry
    the names the human coda gets to say.
    """

    summary: dict[str, int]
    driven: tuple[Job, ...]
    skips: tuple[str, ...] = ()


async def collect(
    sessions: Sessions,
    summary: dict[str, int],
    jobs: list[Job],
    skips: tuple[str, ...] = (),
) -> RunReport:
    """Re-read the driven rows: the db's word, not in-memory copies."""
    driven = await queries.by_op_ids(sessions, [job.op_id for job in jobs])
    return RunReport(summary=summary, driven=tuple(driven), skips=skips)
