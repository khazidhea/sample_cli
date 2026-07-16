import os
from datetime import datetime
from pathlib import Path

from automation_cli.state.models import Run

_STAT_STARTTIME_FIELD = 21


def pid_start_of(pid: int) -> str | None:
    """The pid's kernel start tick — a recycled pid can't match it."""
    try:
        stat = Path(f'/proc/{pid}/stat').read_text()
    except OSError:
        return None
    after_comm = stat.rsplit(')', 1)[-1]
    return after_comm.split()[_STAT_STARTTIME_FIELD - 2]


def run_is_dead(run: Run, now: datetime, stale_after: float) -> bool:
    """Staleness is provable, not guessed — the evidence is local.

    A run is dead when it finalized (finished_at), when its pid is
    gone or recycled, or when it stopped heartbeating for longer
    than --stale-after (wedged).
    """
    if run.finished_at is not None:
        return True
    if not _pid_alive(run.pid, run.pid_start):
        return True
    return _heartbeat_age(run, now) > stale_after


def _pid_alive(pid: int, recorded_start: str | None) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    current_start = pid_start_of(pid)
    if recorded_start is None or current_start is None:
        return True
    return current_start == recorded_start


def _heartbeat_age(run: Run, now: datetime) -> float:
    beat = datetime.fromisoformat(run.heartbeat_at.replace('Z', '+00:00'))
    return (now - beat).total_seconds()
