import json
from types import MappingProxyType

import typer

from automation_cli.engine.report import RunReport
from automation_cli.render import coda, paint

_COUNTER_TONES = MappingProxyType(
    {
        'succeeded': 'ok',
        'failed': 'err',
        'unresolved': 'warn',
        'ambiguous': 'ambig',
        'pending': 'warn',
        'interrupted': 'warn',
    }
)


def emit_report(report: RunReport, output: str) -> None:
    """The run's last words: the coda names outcomes, the counters count them."""
    if output == 'json':
        typer.echo(json.dumps(report.summary))
        return
    painted = paint.stdout_wants_color()
    line = coda.coda_line(report, painted)
    if line:
        typer.echo(line)
    emit_summary(report.summary, output)


def emit_summary(summary: dict[str, int], output: str) -> None:
    if output == 'json':
        typer.echo(json.dumps(summary))
        return
    painted = paint.stdout_wants_color()
    pairs = summary.items()
    counters = [_counter(label, count, painted) for label, count in pairs]
    typer.echo(' · '.join(counters))


def _counter(label: str, count: int, painted: bool) -> str:
    """A zero counter fades out; a live one wears its outcome's color."""
    text = f'{count} {label}'
    if not painted:
        return text
    if not count:
        return paint.tint(text, 'dim')
    tone = _COUNTER_TONES.get(label)
    return paint.tint(text, tone) if tone else text
