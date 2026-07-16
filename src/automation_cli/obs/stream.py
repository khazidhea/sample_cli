import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TextIO

import typer

from automation_cli.core.clock import Clock, rfc3339
from automation_cli.render import paint

_USAGE_EXIT = 2
_LEVEL_TONES = MappingProxyType({'warn': 'warn', 'error': 'err'})


@dataclass
class EventStream:
    """JSON-lines narration for humans and log pipelines.

    Every line carries the full RFC 3339 ts plus run_id, so lines
    correlate unambiguously across same-named operations and
    concurrent runs. Wording here may evolve; the journal is the
    stable vocabulary. On a TTY the lines are painted for reading —
    the JSON underneath is byte-identical to what a pipe receives.
    """

    clock: Clock
    sink: TextIO = field(default_factory=lambda: sys.stderr)
    run_id: str = ''
    painted: bool = field(init=False)

    def __post_init__(self) -> None:
        self.painted = paint.wants_color(self.sink)

    def emit_state(self, job: str, op_id: str, from_status: str, to_status: str) -> None:
        fields = {'job': job, 'op_id': op_id, 'from': from_status, 'to': to_status}
        self.emit('job.state', **fields)

    def emit(self, event: str, level: str = 'info', **fields) -> None:
        ts = rfc3339(self.clock.now())
        line = {'ts': ts, 'level': level, 'event': event, 'run_id': self.run_id, **fields}
        text = json.dumps(line)
        if self.painted:
            text = _paint_line(text, event=event, level=level)
        self.sink.write(f'{text}\n')
        # A file sink is block-buffered; a killed run must not owe the log its tail.
        self.sink.flush()


def _paint_line(text: str, event: str, level: str) -> str:
    """The scenario-playbook look: dim JSON with the event name loud.

    A warn or error line keeps one alarm color end to end.
    """
    tone = _LEVEL_TONES.get(level)
    if tone is not None:
        return paint.tint(text, tone)
    marker = f'"event": "{event}"'
    head, found, tail = text.partition(marker)
    if not found:
        return paint.tint(text, 'dim')
    loud = paint.tint(f'"{event}"', 'bold')
    dim_head = paint.tint(head, 'dim')
    dim_tail = paint.tint(tail, 'dim')
    return f'{dim_head}"event": {loud}{dim_tail}'


def open_sink(log_file: Path | None) -> TextIO:
    """--log-file redirects the event stream; stderr is the default.

    Append mode: consecutive runs share one log. An unopenable path
    is a usage error — nothing has been submitted or written yet.
    """
    if log_file is None:
        return sys.stderr
    try:
        return log_file.open('a', encoding='utf-8')
    except OSError as error:
        reason = error.strerror or str(error)
        typer.echo(f'error: --log-file {log_file}: {reason} (exit 2; nothing written)', err=True)
        raise typer.Exit(_USAGE_EXIT) from error
