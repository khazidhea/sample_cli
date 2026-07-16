import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Annotated

import typer

from automation_cli.cli import units, validate
from automation_cli.cli.options import GlobalOpts, SubmitOpts, TuningOpts
from automation_cli.core import exit_codes
from automation_cli.engine.run_submit import run_submit
from automation_cli.render.summary_out import emit_summary

DEFAULT_STATE_FILE = Path('./state.db')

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
MaxAttemptsFlag = Annotated[int, typer.Option(
    '--max-attempts',
    help='Retry budget per job, per run.',
)]
BackoffBaseFlag = Annotated[str, typer.Option(
    '--backoff-base',
    help='First retry delay; doubles per attempt, capped at 30s.',
)]
TimeoutFlag = Annotated[str, typer.Option(
    '--timeout',
    help='Per-request timeout.',
)]
RateFlag = Annotated[str, typer.Option(
    '--rate',
    help='Starting pace; halves on 429.',
)]
ReconcileAttemptsFlag = Annotated[int, typer.Option(
    '--reconcile-attempts',
    help='GET-by-key budget per ambiguous row; spent means parked.',
)]
DrainGraceFlag = Annotated[str, typer.Option(
    '--drain-grace',
    help='On SIGINT/SIGTERM, how long in-flight requests may finish.',
)]
StaleAfterFlag = Annotated[str, typer.Option(
    '--stale-after',
    help='Heartbeat age past which a run may be declared dead.',
)]


def submit(
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = DEFAULT_STATE_FILE,
    output: OutputFlag = 'text',
    input_file: InputFlag = None,
    force: ForceFlag = False,
    concurrency: ConcurrencyFlag = 4,
    max_attempts: MaxAttemptsFlag = 5,
    backoff_base: BackoffBaseFlag = '500ms',
    timeout: TimeoutFlag = '10s',
    rate: RateFlag = '10/s',
    reconcile_attempts: ReconcileAttemptsFlag = 3,
    drain_grace: DrainGraceFlag = '5s',
    stale_after: StaleAfterFlag = '60s',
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
        tuning=parse_tuning(
            concurrency=concurrency,
            max_attempts=max_attempts,
            backoff_base=backoff_base,
            timeout=timeout,
            rate=rate,
            reconcile_attempts=reconcile_attempts,
            drain_grace=drain_grace,
            stale_after=stale_after,
        ),
    )
    argv = json.dumps(
        {'command': 'submit', 'flags': dataclasses.asdict(opts)},
        default=str,
    )
    summary = asyncio.run(run_submit(opts, argv))
    emit_summary(summary, output)
    raise typer.Exit(exit_codes.resolve(summary))


def parse_tuning(
    concurrency: int,
    max_attempts: int,
    backoff_base: str,
    timeout: str,
    rate: str,
    reconcile_attempts: int,
    drain_grace: str,
    stale_after: str,
) -> TuningOpts:
    """Convert flag strings into the one write-run dials value."""
    return TuningOpts(
        concurrency=concurrency,
        max_attempts=max_attempts,
        backoff_base=units.parse_duration(backoff_base),
        timeout=units.parse_duration(timeout),
        rate=units.parse_rate(rate),
        reconcile_attempts=reconcile_attempts,
        drain_grace=units.parse_duration(drain_grace),
        stale_after=units.parse_duration(stale_after),
    )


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
