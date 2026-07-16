"""The human coda after a write run: one line naming the outcomes.

Rendered only for --output text — --output json keeps the summary
contract. The glyphs (✔ ✖ ⊘ ?) are content and reach pipes too;
color stays TTY-only paint.
"""

import json

from automation_cli.core import status
from automation_cli.engine.report import RunReport
from automation_cli.render import paint
from automation_cli.state.models import Job

_LIST_LIMIT = 4


def coda_line(report: RunReport, painted: bool) -> str:
    """`✔ web-02  i-07c210   ✖ gpu-01  invalid_input …` — or ''."""
    segments = [
        *_skip_segments(report, painted),
        *_success_segments(report.driven, painted),
        *_failure_segments(report.driven, painted),
        *_parked_segments(report.driven, painted),
    ]
    return '   '.join(segments)


def _skip_segments(report: RunReport, painted: bool) -> list[str]:
    if not report.skips:
        return []
    if report.driven:
        names = ', '.join(report.skips)
        return [paint.tint_when(painted, f'⊘ {names} skipped', 'ambig')]
    note = f'⊘ all {len(report.skips)} jobs already provisioned — nothing to do'
    if len(report.skips) == 1:
        note = f'⊘ {report.skips[0]} already provisioned — nothing to do'
    return [paint.tint_when(painted, note, 'ambig')]


def _success_segments(driven: tuple[Job, ...], painted: bool) -> list[str]:
    provisioned = [job for job in driven if job.status == status.SUCCEEDED]
    if len(provisioned) > _LIST_LIMIT:
        return [paint.tint_when(painted, f'✔ {len(provisioned)} provisioned', 'ok')]
    if len(provisioned) == 1:
        return [_lone_success(provisioned[0], painted)]
    return [_success(job, painted) for job in provisioned]


def _success(job: Job, painted: bool) -> str:
    head = paint.tint_when(painted, f'✔ {job.name}', 'ok')
    return f'{head}  {job.instance_id}'


def _lone_success(job: Job, painted: bool) -> str:
    """A single job earns the long form: `✔ web-01   c5.large · eu-west-1 · i-…`."""
    payload = json.loads(job.payload)
    fragments = (payload.get('type'), payload.get('region'), job.instance_id)
    details = ' · '.join(fragment for fragment in fragments if fragment)
    head = paint.tint_when(painted, f'✔ {job.name}', 'ok')
    return f'{head}   {details}'


def _failure_segments(driven: tuple[Job, ...], painted: bool) -> list[str]:
    lost = [job for job in driven if job.status == status.FAILED]
    return [_failure(job, painted) for job in lost]


def _failure(job: Job, painted: bool) -> str:
    head = paint.tint_when(painted, f'✖ {job.name}', 'err')
    reason = job.reason or job.status
    return f'{head}  {reason}'


def _parked_segments(driven: tuple[Job, ...], painted: bool) -> list[str]:
    parked = [job for job in driven if job.status == status.AMBIGUOUS]
    notes = [f'? {job.name} outcome unknown' for job in parked]
    return [paint.tint_when(painted, note, 'ambig') for note in notes]
