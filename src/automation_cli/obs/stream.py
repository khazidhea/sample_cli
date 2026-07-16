import json
import sys
from dataclasses import dataclass, field
from typing import TextIO

from automation_cli.core.clock import Clock, rfc3339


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

    def emit_state(
        self,
        job: str,
        op_id: str,
        from_status: str,
        to_status: str,
    ) -> None:
        fields = {
            'job': job,
            'op_id': op_id,
            'from': from_status,
            'to': to_status,
        }
        self.emit('job.state', **fields)

    def emit(self, event: str, level: str = 'info', **fields) -> None:
        line = {
            'ts': rfc3339(self.clock.now()),
            'level': level,
            'event': event,
            'run_id': self.run_id,
            **fields,
        }
        json.dump(line, self.sink)
        self.sink.write('\n')
