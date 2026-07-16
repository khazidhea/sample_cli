import asyncio
import dataclasses
import json

import typer

from automation_cli.cli import validate
from automation_cli.cli.options import GlobalOpts, ResumeOpts
from automation_cli.cli.status_cmd import JobArg
from automation_cli.cli.submit_cmd import (
    DEFAULT_STATE_FILE,
    BackoffBaseFlag,
    ConcurrencyFlag,
    DrainGraceFlag,
    EndpointFlag,
    InputFlag,
    MaxAttemptsFlag,
    OutputFlag,
    RateFlag,
    ReconcileAttemptsFlag,
    StaleAfterFlag,
    StateFileFlag,
    TimeoutFlag,
    parse_tuning,
)
from automation_cli.core import exit_codes
from automation_cli.core.hashing import payload_hash
from automation_cli.engine.run_resume import run_resume
from automation_cli.render.summary_out import emit_summary


def resume(
    job: JobArg = None,
    endpoint: EndpointFlag = 'http://localhost:8080',
    state_file: StateFileFlag = DEFAULT_STATE_FILE,
    output: OutputFlag = 'text',
    input_file: InputFlag = None,
    concurrency: ConcurrencyFlag = 4,
    max_attempts: MaxAttemptsFlag = 5,
    backoff_base: BackoffBaseFlag = '500ms',
    timeout: TimeoutFlag = '10s',
    rate: RateFlag = '10/s',
    reconcile_attempts: ReconcileAttemptsFlag = 3,
    drain_grace: DrainGraceFlag = '5s',
    stale_after: StaleAfterFlag = '60s',
) -> None:
    """Finish what a previous run left."""
    scope_hashes = None
    if input_file is not None:
        scope_hashes = {
            payload_hash(payload)
            for payload in validate.load_batch(input_file)
        }
    opts = ResumeOpts(
        common=GlobalOpts(
            endpoint=endpoint,
            state_file=state_file,
            output=output,
        ),
        selector=job,
        scope_hashes=scope_hashes,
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
        {'command': 'resume', 'flags': dataclasses.asdict(opts)},
        default=str,
    )
    summary = asyncio.run(run_resume(opts, argv))
    emit_summary(summary, output)
    raise typer.Exit(exit_codes.resolve(summary))
