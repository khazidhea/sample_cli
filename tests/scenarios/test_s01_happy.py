from tests.helpers import run_cli

WEB01_FLAGS = [
    '--name', 'web-01',
    '--type', 'c5.large',
    '--region', 'eu-west-1',
    '--image', 'ubuntu-24.04',
]


def submit_web01(server, tmp_path, extra: list[str] | None = None):
    return run_cli([
        'submit',
        *WEB01_FLAGS,
        '--endpoint', server.base_url,
        '--state-file', str(tmp_path / 'state.db'),
        '--output', 'json',
        *(extra or []),
    ])


def test_single_inline_job_succeeds(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    outcome = submit_web01(server, tmp_path)

    assert outcome.exit_code == 0
    summary = outcome.summary()
    assert summary['succeeded'] == 1
    assert summary['skipped'] == 0
    assert summary['failed'] == 0


def test_created_instance_exists_server_side(fakecloud, tmp_path):
    server = fakecloud(seed=42)

    submit_web01(server, tmp_path)

    assert server.app.state.store.ordinals == {'web-01': 1}
