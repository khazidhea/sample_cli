import asyncio
from pathlib import Path
from typing import Annotated

import typer

from automation_cli.cli import units
from automation_cli.cli.options import GlobalOpts, StatusOpts
from automation_cli.cli.submit_cmd import (
    EndpointFlag,
    OutputFlag,
    StateFileFlag,
)
from automation_cli.engine.run_status import run_status

JobArg = Annotated[str | None, typer.Argument(
    metavar='[job]',
    help='Select by name, payload hash, key, or op id.',
)]
HistoryFlag = Annotated[bool, typer.Option(
    '--history',
    help='Full event journal for the job.',
)]
VerifyFlag = Annotated[bool, typer.Option(
    '--verify',
    help='Cross-check the server by idempotency key, report drift.',
)]
AttentionFlag = Annotated[bool, typer.Option(
    '--attention',
    help='Show only failed, ambiguous, stale in_flight, orphaned pending.',
)]
FailIfAnyFlag = Annotated[bool, typer.Option(
    '--fail-if-any',
    help='Exit 1 when the attention list is non-empty (cron/CI).',
)]


def status(
    job: JobArg = None,
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = Path('./state.db'),
    output: OutputFlag = 'text',
    history: HistoryFlag = False,
    verify: VerifyFlag = False,
    attention: AttentionFlag = False,
    fail_if_any: FailIfAnyFlag = False,
    stale_after: Annotated[str, typer.Option('--stale-after')] = '60s',
) -> None:
    """Read state; never writes a row."""
    opts = StatusOpts(
        common=GlobalOpts(
            endpoint=endpoint,
            state_file=state_file,
            output=output,
        ),
        selector=job,
        history=history,
        verify=verify,
        attention=attention,
        fail_if_any=fail_if_any,
        stale_after=units.parse_duration(stale_after),
    )
    raise typer.Exit(asyncio.run(run_status(opts)))
