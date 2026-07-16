import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

_WAIT_TIMEOUT = 30.0
_POLL = 0.01


@dataclass
class CliProcess:
    """A real automation-cli process with a live stderr reader."""

    process: subprocess.Popen
    events: list[dict] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    reader: threading.Thread | None = None

    def wait_for_event(self, predicate, timeout: float = _WAIT_TIMEOUT):
        """Block until an already-seen or future event matches."""
        deadline = time.monotonic() + timeout
        seen = 0
        while time.monotonic() < deadline:
            snapshot = list(self.events)
            for event in snapshot[seen:]:
                if predicate(event):
                    return event
            seen = len(snapshot)
            time.sleep(_POLL)
        raise TimeoutError('no matching stderr event arrived in time')

    def count_events(self, predicate) -> int:
        return sum(1 for event in list(self.events) if predicate(event))

    def finish(self, timeout: float = _WAIT_TIMEOUT) -> int:
        self.process.wait(timeout=timeout)
        if self.reader is not None:
            self.reader.join(timeout=5)
        return self.process.returncode

    def stdout_text(self) -> str:
        assert self.process.stdout is not None
        return self.process.stdout.read()


def spawn_cli(args: list[str]) -> CliProcess:
    process = subprocess.Popen(
        [sys.executable, '-m', 'automation_cli', *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    handle = CliProcess(process=process)
    handle.reader = threading.Thread(
        target=_read_stderr,
        args=(process, handle),
        daemon=True,
    )
    handle.reader.start()
    return handle


def _read_stderr(process: subprocess.Popen, handle: CliProcess) -> None:
    assert process.stderr is not None
    for line in process.stderr:
        handle.lines.append(line)
        if line.startswith('{'):
            handle.events.append(json.loads(line))


def created_201(event: dict) -> bool:
    return event.get('event') == 'http.response' and event.get('status') == 201
