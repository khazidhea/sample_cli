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

# The two delayed replies pin both slots once the 3rd 201 lands;
# node-04's reply fits the 500ms drain grace, node-05's cannot.
SCRIPT = [
    {'match': 'node-04', 'fault': 'delay_response_after_create', 'delay_ms': 250},
    {'match': 'node-05', 'fault': 'delay_response_after_create', 'delay_ms': 3000},
]


def interrupted_submit(server, tmp_path):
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
            '--drain-grace',
            '500ms',
            '--timeout',
            '10s',
            '--backoff-base',
            '5ms',
        ]
    )
    handle.wait_for_event(lambda event: handle.count_events(created_201) >= 3)
    for pinned in ('node-04', 'node-05'):
        handle.wait_for_event(_request_of(pinned))
    handle.process.send_signal(signal.SIGINT)
    return handle


def _request_of(name):
    def predicate(event):
        is_request = event.get('event') == 'http.request'
        return is_request and event.get('job') == name

    return predicate


def status_counts(tmp_path):
    statuses = [job['status'] for job in read_jobs(tmp_path / 'state.db')]
    return dict(Counter(statuses))


def test_sigint_drains_then_exits_three(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)

    handle = interrupted_submit(server, tmp_path)

    assert handle.finish() == 3
    assert status_counts(tmp_path) == {'succeeded': 4, 'ambiguous': 1, 'pending': 5}
    drain_timeouts = [event for event in handle.events if event['event'] == 'drain.timeout']
    assert [event['job'] for event in drain_timeouts] == ['node-05']
    assert_invariants(tmp_path / 'state.db')


def test_resume_settles_the_drain_leftovers(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=SCRIPT)
    handle = interrupted_submit(server, tmp_path)
    assert handle.finish() == 3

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
    assert outcome.summary()['succeeded'] == 6
    assert status_counts(tmp_path) == {'succeeded': 10}
    reconciled = next(event for event in outcome.stderr_events if event['event'] == 'reconcile.found')
    assert reconciled['job'] == 'node-05'
    assert_invariants(tmp_path / 'state.db')
