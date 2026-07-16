import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Annotated

import typer

from automation_cli.cli.options import GlobalOpts, InlineJob, SubmitOpts
from automation_cli.engine.run_submit import run_submit
from automation_cli.render.summary_out import emit_summary

EndpointFlag = Annotated[str, typer.Option(
    '--endpoint',
    envvar='AUTOMATION_ENDPOINT',
    help='Service URL.',
)]
StateFileFlag = Annotated[Path, typer.Option(
    '--state-file',
    help='SQLite state file, created on first run.',
)]
OutputFlag = Annotated[str, typer.Option(
    '--output',
    help='Format of the result on stdout: text | json.',
)]


def submit(
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = Path('./state.db'),
    output: OutputFlag = 'text',
    name: Annotated[str | None, typer.Option('--name')] = None,
    type_: Annotated[str | None, typer.Option('--type')] = None,
    region: Annotated[str | None, typer.Option('--region')] = None,
    image: Annotated[str | None, typer.Option('--image')] = None,
) -> None:
    """Register and provision jobs."""
    inline = None
    if name and type_ and region and image:
        inline = InlineJob(name=name, type=type_, region=region, image=image)
    opts = SubmitOpts(
        common=GlobalOpts(
            endpoint=endpoint,
            state_file=state_file,
            output=output,
        ),
        inline=inline,
    )
    argv = json.dumps(
        {'command': 'submit', 'flags': dataclasses.asdict(opts)},
        default=str,
    )
    summary = asyncio.run(run_submit(opts, argv))
    emit_summary(summary, output)
    raise typer.Exit(0)
