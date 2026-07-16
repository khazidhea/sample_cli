import signal
from collections import Counter
from pathlib import Path

import pytest

from tests.db_reader import read_jobs
from tests.helpers import SEED, run_cli
from tests.invariants import assert_invariants
from tests.proc_harness import created_201, spawn_cli

pytestmark = pytest.mark.subprocess

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'

# node-04 is created but its reply never arrives before the kill;
# node-05 is never processed at all. Both slots sit pinned.
SCRIPT = [
    {'match': 'node-04', 'fault': 'delay_response_after_create', 'delay_ms': 8000},
    {'match': 'node-05', 'fault': 'stall_before_create', 'times': 1},
]


def killed_submit(server, tmp_path):
    handle = spawn_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'fleet-10.jsonl'),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--concurrency',
            '2',
            '--timeout',
            '20s',
            '--backoff-base',
            '5ms',
        ]
    )
    handle.wait_for_event(lambda event: handle.count_events(created_201) >= 3)
    for pinned in ('node-04', 'node-05'):
        handle.wait_for_event(_request_of(pinned))
    handle.process.send_signal(signal.SIGKILL)
    return handle


def _request_of(name):
    def predicate(event):
        is_request = event.get('event') == 'http.request'
        return is_request and event.get('job') == name

    return predicate


def status_counts(tmp_path):
    statuses = [job['status'] for job in read_jobs(tmp_path / 'state.db')]
    return dict(Counter(statuses))


def test_sigkill_leaves_honest_evidence(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)

    handle = killed_submit(server, tmp_path)

    assert handle.finish() == -signal.SIGKILL
    assert status_counts(tmp_path) == {'succeeded': 3, 'in_flight': 2, 'pending': 5}


def test_resume_reconciles_the_stale_rows(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)
    handle = killed_submit(server, tmp_path)
    assert handle.finish() == -signal.SIGKILL

    outcome = run_cli(
        [
            'resume',
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
            '--backoff-base',
            '5ms',
        ]
    )

    assert outcome.exit_code == 0
    assert status_counts(tmp_path) == {'succeeded': 10}
    plan = next(event for event in outcome.stderr_events if event['event'] == 'resume.plan')
    assert plan['pending'] == 5
    assert plan['in_flight_stale'] == 2
    recovered = next(event for event in outcome.stderr_events if event['event'] == 'recover.stale')
    assert set(recovered['jobs']) == {'node-04', 'node-05'}
    found = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.found')
    assert found['job'] == 'node-04'
    not_found = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.not_found')
    assert not_found['job'] == 'node-05'
    assert_invariants(tmp_path / 'state.db')
