import json

import typer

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
    for job in rows:
        typer.echo(_text_line(job))


_NEXT_MOVES = (
    ('invalid_input', 'fix payload, re-submit'),
    ('retry_budget_exhausted', 'check service, re-submit'),
    ('reconcile_unavailable', 'resume when the service recovers'),
)


def print_attention(rows: list[Job], output: str) -> None:
    """Triage output doubles as the runbook: state, reason, move."""
    if output == 'json':
        typer.echo(json.dumps([
            {**row_as_dict(job), 'reason': job.reason}
            for job in rows
        ]))
        return
    typer.echo(f'NEEDS ATTENTION ({len(rows)} jobs)')
    for job in rows:
        reason = job.reason or job.status
        move = _next_move(job)
        typer.echo(
            f'{job.name}  {job.status}  {reason}'
            f'  att {job.attempts}  → {move}',
        )


def _next_move(job: Job) -> str:
    for mark, move in _NEXT_MOVES:
        if mark in (job.reason or ''):
            return move
    return 'resume'


def print_history(events: list[Event]) -> None:
    for event in events:
        arrow = _arrow(event.from_status, event.to_status)
        typer.echo(
            f'{event.ts}  {event.run_id}  {event.event}  {arrow}',
        )


def _text_line(job: Job) -> str:
    marker = '' if job.superseded_by is None else ' (superseded)'
    instance = job.instance_id or '—'
    return (
        f'{job.name}  {job.status}   attempts {job.attempts} · '
        f'{instance} · key {job.key} · '
        f'updated {job.updated_at}{marker}'
    )


def _arrow(from_status: str | None, to_status: str | None) -> str:
    if to_status is None:
        return ''
    if from_status is None:
        return f'→ {to_status}'
    return f'{from_status} → {to_status}'
