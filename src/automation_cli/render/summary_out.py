import json

import typer


def emit_summary(summary: dict[str, int], output: str) -> None:
    if output == 'json':
        typer.echo(json.dumps(summary))
        return
    counters = ' · '.join(
        f'{count} {label}' for label, count in summary.items()
    )
    typer.echo(counters)
