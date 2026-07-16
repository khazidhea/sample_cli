import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

import typer

from automation_cli.core.clock import Clock, rfc3339

_USAGE_EXIT = 2


@dataclass
class EventStream:
    """JSON-lines narration for humans and log pipelines.

    Every line carries the full RFC 3339 ts plus run_id, so lines
    correlate unambiguously across same-named operations and
    concurrent runs. Wording here may evolve; the journal is the
    stable vocabulary.
    """

    clock: Clock
    sink: TextIO = field(default_factory=lambda: sys.stderr)
    run_id: str = ''

    def emit_state(self, job: str, op_id: str, from_status: str, to_status: str) -> None:
        fields = {'job': job, 'op_id': op_id, 'from': from_status, 'to': to_status}
        self.emit('job.state', **fields)

    def emit(self, event: str, level: str = 'info', **fields) -> None:
        ts = rfc3339(self.clock.now())
        line = {'ts': ts, 'level': level, 'event': event, 'run_id': self.run_id, **fields}
        json.dump(line, self.sink)
        self.sink.write('\n')
        # A file sink is block-buffered; a killed run must not owe the log its tail.
        self.sink.flush()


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
