import asyncio
from datetime import UTC, datetime
from http import HTTPStatus

import niquests
import typer

from automation_cli.cli.options import StatusOpts
from automation_cli.net import api
from automation_cli.render import status_view
from automation_cli.state import guard
from automation_cli.state.engine import EngineLease, sessions_for
from automation_cli.state.models import Job
from automation_cli.state.repo import queries

_ALARM_EXIT = 1
_LOOKUP_TIMEOUT = 10.0


async def run_status(opts: StatusOpts) -> int:
    """Read state; never write a row, not even in runs."""
    state_file = opts.common.state_file
    file_exists = await asyncio.to_thread(state_file.exists)
    if not file_exists:
        typer.echo(f'error: no state file at {state_file}', err=True)
        return _ALARM_EXIT
    await guard.ensure_endpoint_matches(opts.common.state_file, opts.common.endpoint)
    async with EngineLease(opts.common.state_file) as engine:
        return await _report(sessions_for(engine), opts)


async def _report(sessions, opts: StatusOpts) -> int:
    if opts.attention:
        return await _report_attention(sessions, opts)
    rows = await _select_rows(sessions, opts.selector)
    if opts.selector is not None and not rows:
        typer.echo(f'error: unknown job {opts.selector}', err=True)
        return _ALARM_EXIT
    if opts.history:
        events = await queries.history_of(sessions, [job.op_id for job in rows])
        status_view.print_history(events)
        return 0
    if opts.verify:
        return await _verify_all(opts, rows)
    status_view.print_rows(rows, opts.common.output)
    return 0


async def _select_rows(sessions, selector: str | None) -> list[Job]:
    """A selector addresses operations by identity; none lists them all."""
    if selector is None:
        return await queries.all_operations(sessions)
    return await queries.find_operations(sessions, selector)


async def _report_attention(sessions, opts: StatusOpts) -> int:
    rows = await queries.attention_rows(sessions, _utc_now(), opts.stale_after)
    status_view.print_attention(rows, opts.common.output)
    if opts.fail_if_any and rows:
        return _ALARM_EXIT
    return 0


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def _verify_all(opts: StatusOpts, rows: list[Job]) -> int:
    async with niquests.AsyncSession() as http:
        checks = [_server_agrees(http, opts.common.endpoint, job) for job in rows]
        agreements = await asyncio.gather(*checks)
    for job, agrees in zip(rows, agreements, strict=True):
        verdict = 'matches ✓' if agrees else 'drift ✗'
        typer.echo(f'{job.name}  {job.status}   server: {verdict}')
    return 0 if all(agreements) else _ALARM_EXIT


async def _server_agrees(http: niquests.AsyncSession, endpoint: str, job: Job) -> bool:
    """One GET by idempotency key; report agreement, never 'fix'."""
    reply = await api.lookup_by_key(http, endpoint, job.key, request_timeout=_LOOKUP_TIMEOUT)
    if reply.status != HTTPStatus.OK:
        return False
    return reply.body.get('instance_id') == job.instance_id
