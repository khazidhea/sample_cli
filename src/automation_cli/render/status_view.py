import json

import typer

from automation_cli.render import paint
from automation_cli.state.models import Event, Job


def row_as_dict(job: Job) -> dict:
    return {
        'job': job.name,
        'status': job.status,
        'attempts': job.attempts,
        'instance_id': job.instance_id,
        'key': job.key,
        'op_id': job.op_id,
        'live': job.superseded_by is None,
    }


def print_rows(rows: list[Job], output: str) -> None:
    if output == 'json':
        payload = [row_as_dict(job) for job in rows]
        rendered = payload[0] if len(payload) == 1 else payload
        typer.echo(json.dumps(rendered))
        return
    painted = paint.stdout_wants_color()
    for job in rows:
        typer.echo(_text_line(job, painted=painted))


_NEXT_MOVES = (
    ('invalid_input', 'fix payload, re-submit'),
    ('retry_budget_exhausted', 'check service, re-submit'),
    ('reconcile_unavailable', 'resume when the service recovers'),
)


def print_attention(rows: list[Job], output: str) -> None:
    """Triage output doubles as the runbook: state, reason, move."""
    if output == 'json':
        payload = [{**row_as_dict(job), 'reason': job.reason} for job in rows]
        typer.echo(json.dumps(payload))
        return
    painted = paint.stdout_wants_color()
    header = f'NEEDS ATTENTION ({len(rows)} jobs)'
    typer.echo(paint.tint_when(painted, header, 'bold'))
    for job in rows:
        typer.echo(_attention_line(job, painted))


def _attention_line(job: Job, painted: bool) -> str:
    reason = job.reason or job.status
    tone = paint.STATUS_TONES.get(job.status, 'bold')
    glyph = paint.STATUS_GLYPHS.get(job.status, '·')
    name = paint.tint_when(painted, f'{glyph} {job.name}', tone)
    status = paint.tint_when(painted, job.status, tone)
    move = paint.tint_when(painted, f'→ {_next_move(job)}', 'dim')
    return f'{name}  {status}  {reason}  att {job.attempts}  {move}'


def _next_move(job: Job) -> str:
    for mark, move in _NEXT_MOVES:
        if mark in (job.reason or ''):
            return move
    return 'resume'


def print_history(events: list[Event]) -> None:
    painted = paint.stdout_wants_color()
    for event in events:
        arrow = _arrow(event.from_status, event.to_status)
        line = f'{event.ts}  {event.run_id}  {event.event}  {arrow}'
        typer.echo(paint.tint_when(painted, line, 'dim'))


def _text_line(job: Job, painted: bool) -> str:
    marker = '' if job.superseded_by is None else ' (superseded)'
    instance = job.instance_id or '—'
    tail = f'attempts {job.attempts} · {instance} · key {job.key} · updated {job.updated_at}{marker}'
    tone = paint.STATUS_TONES.get(job.status, 'bold')
    head = paint.tint_when(painted, f'{job.name}  {job.status}', tone)
    return f'{head}   {tail}'


def _arrow(from_status: str | None, to_status: str | None) -> str:
    if to_status is None:
        return ''
    if from_status is None:
        return f'→ {to_status}'
    return f'{from_status} → {to_status}'
