import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from fakecloud.app import create_app
from fakecloud.chaos import Dials

app = typer.Typer(help='Simulated cloud API with injectable failures.')

DEFAULT_SEED = 42

RateLimitFlag = Annotated[str | None, typer.Option(
    '--rate-limit',
    help='Hidden 429 threshold, e.g. 5/s.',
)]
ScriptFlag = Annotated[Path | None, typer.Option(
    '--script',
    help='faults.jsonl: per-name scripted faults for exact replays.',
)]


def serve(
    port: Annotated[int, typer.Option('--port')] = 8080,
    host: Annotated[str, typer.Option('--host')] = '127.0.0.1',
    seed: Annotated[int, typer.Option('--seed')] = DEFAULT_SEED,
    script: ScriptFlag = None,
    rate_limit: RateLimitFlag = None,
    latency_ms: Annotated[int, typer.Option('--latency-ms')] = 0,
    fail_rate: Annotated[float, typer.Option('--fail-rate')] = 0,
    drop_after_create: Annotated[
        float, typer.Option('--drop-after-create'),
    ] = 0,
    fail_after_create: Annotated[
        float, typer.Option('--fail-after-create'),
    ] = 0,
) -> None:
    """Serve the fake cloud with the given dials and fault script."""
    ts = datetime.now(UTC).isoformat(timespec='seconds')
    typer.echo(json.dumps({
        'ts': ts,
        'level': 'info',
        'event': 'fakecloud.start',
        'addr': f'{host}:{port}',
        'seed': seed,
    }))
    uvicorn.run(
        create_app(
            seed=seed,
            script=_load_script(script),
            rate_limit=_parse_rate(rate_limit),
            latency=latency_ms / 1000,
            dials=Dials(
                fail_rate=fail_rate,
                drop_after_create=drop_after_create,
                fail_after_create=fail_after_create,
            ),
        ),
        host=host,
        port=port,
        log_level='warning',
    )


# A single command collapses into the root app on purpose:
# the binary is invoked as `fakecloud --port 8080 --seed 42`.
app.command()(serve)


def _load_script(script: Path | None) -> list[dict] | None:
    if script is None:
        return None
    lines = script.read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _parse_rate(rate_limit: str | None) -> float | None:
    if rate_limit is None:
        return None
    return float(rate_limit.removesuffix('/s'))


def main() -> None:
    app()
