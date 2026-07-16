from collections import defaultdict
from pathlib import Path

from automation_cli.core.fold import fold
from tests.db_reader import read_events, read_jobs


def assert_invariants(state_file: Path) -> None:
    """The two spec invariants, checked after every scenario.

    fold(events) == jobs.status — the snapshot is a materialized
    view of the journal; attempts == COUNT(attempt.started events).
    """
    events_by_op = defaultdict(list)
    for event in read_events(state_file):
        if event['op_id'] is not None:
            events_by_op[event['op_id']].append(event['event'])
    for job in read_jobs(state_file):
        op_events = events_by_op[job['op_id']]
        assert fold(op_events) == job['status'], job['op_id']
        started = op_events.count('attempt.started')
        assert job['attempts'] == started, job['op_id']
