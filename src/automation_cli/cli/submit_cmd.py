import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Annotated

import typer

from automation_cli.cli import validate
from automation_cli.cli.options import GlobalOpts, SubmitOpts
from automation_cli.core import exit_codes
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
InputFlag = Annotated[Path | None, typer.Option(
    '--input',
    help='JSONL file of jobs; mutually exclusive with inline flags.',
)]
ForceFlag = Annotated[bool, typer.Option(
    '--force',
    help='Resubmit an already-succeeded payload as a new operation.',
)]
ConcurrencyFlag = Annotated[int, typer.Option(
    '--concurrency',
    help='Max in-flight requests.',
)]


def submit(
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = Path('./state.db'),
    output: OutputFlag = 'text',
    input_file: InputFlag = None,
    force: ForceFlag = False,
    concurrency: ConcurrencyFlag = 4,
    name: Annotated[str | None, typer.Option('--name')] = None,
    type_: Annotated[str | None, typer.Option('--type')] = None,
    region: Annotated[str | None, typer.Option('--region')] = None,
    image: Annotated[str | None, typer.Option('--image')] = None,
) -> None:
    """Register and provision jobs."""
    inline_flags = (name, type_, region, image)
    validate.ensure_valid_usage(input_file is not None, inline_flags, force)
    jobs = _collect_jobs(input_file, inline_flags)
    opts = SubmitOpts(
        common=GlobalOpts(
            endpoint=endpoint,
            state_file=state_file,
            output=output,
        ),
        jobs=jobs,
        force=force,
        concurrency=concurrency,
    )
    argv = json.dumps(
        {'command': 'submit', 'flags': dataclasses.asdict(opts)},
        default=str,
    )
    summary = asyncio.run(run_submit(opts, argv))
    emit_summary(summary, output)
    raise typer.Exit(exit_codes.resolve(summary))


def _collect_jobs(
    input_file: Path | None,
    inline_flags: tuple[str | None, ...],
) -> tuple[dict, ...]:
    if input_file is not None:
        return tuple(validate.load_batch(input_file))
    name, type_, region, image = inline_flags
    return ({
        'name': name,
        'type': type_,
        'region': region,
        'image': image,
    },)
