from pathlib import Path

import pytest

from tests.db_reader import read_jobs, read_runs
from tests.helpers import SEED
from tests.invariants import assert_invariants
from tests.proc_harness import spawn_cli

pytestmark = pytest.mark.subprocess

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'


def spawn_submit(server, tmp_path):
    return spawn_cli(
        [
            'submit',
            '--input',
            str(INSTANCES / 'fleet-10.jsonl'),
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--backoff-base',
            '5ms',
            '--timeout',
            '10s',
        ]
    )


def test_two_processes_split_the_work_without_overlap(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, latency=0.2)

    first = spawn_submit(server, tmp_path)
    first.wait_for_event(lambda event: event.get('event') == 'batch.accepted')
    second = spawn_submit(server, tmp_path)

    assert first.finish(timeout=60) == 0
    assert second.finish(timeout=60) == 0
    store = server.app.state.store
    assert len(store.instances) == 10
    assert set(store.ordinals.values()) == {1}
    jobs = read_jobs(tmp_path / 'state.db')
    assert len(jobs) == 10
    assert {job['status'] for job in jobs} == {'succeeded'}
    assert len({job['key'] for job in jobs}) == 10
    claimants = {job['claimed_by_run'] for job in jobs}
    run_ids = {run['run_id'] for run in read_runs(tmp_path / 'state.db')}
    assert claimants <= run_ids
    assert_invariants(tmp_path / 'state.db')


def test_registration_race_mints_one_key_per_payload(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, latency=0.1)

    first = spawn_submit(server, tmp_path)
    second = spawn_submit(server, tmp_path)

    assert first.finish(timeout=60) == 0
    assert second.finish(timeout=60) == 0
    jobs = read_jobs(tmp_path / 'state.db')
    assert len(jobs) == 10
    assert len({job['hash'] for job in jobs}) == 10
