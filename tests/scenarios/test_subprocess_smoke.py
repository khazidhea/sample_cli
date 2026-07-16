import json

import pytest

from tests.helpers import SEED
from tests.proc_harness import spawn_cli

pytestmark = pytest.mark.subprocess


def test_real_process_submits_and_exits_zero(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)

    handle = spawn_cli(
        [
            'submit',
            '--name',
            'web-01',
            '--type',
            'c5.large',
            '--region',
            'eu-west-1',
            '--image',
            'ubuntu-24.04',
            '--endpoint',
            server.base_url,
            '--state-file',
            str(tmp_path / 'state.db'),
            '--output',
            'json',
        ]
    )

    assert handle.finish() == 0
    summary = json.loads(handle.stdout_text())
    assert summary['succeeded'] == 1
    assert any(event['event'] == 'http.response' for event in handle.events)
