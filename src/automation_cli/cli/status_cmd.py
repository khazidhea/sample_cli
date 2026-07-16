import asyncio
from pathlib import Path
from typing import Annotated

import typer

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


def status(
    job: JobArg = None,
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = Path('./state.db'),
    output: OutputFlag = 'text',
    history: HistoryFlag = False,
    verify: VerifyFlag = False,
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
    )
    raise typer.Exit(asyncio.run(run_status(opts)))
