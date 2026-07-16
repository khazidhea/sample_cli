import json
from pathlib import Path

from tests.helpers import SEED, run_cli

INSTANCES = Path(__file__).parent.parent / 'fixtures' / 'jobs'

# One longer-lived operator db absorbs several batches:
# a clean batch, a terminal 400, a budget-exhausted 500-streak,
# and a parked ambiguous — then triage reads it all back.
OPERATOR_SCRIPT = [
    {'match': 'web-09', 'fault': 'http_500', 'times': 5},
    {'match': 'node-11', 'fault': 'stall_before_create', 'times': 1},
    {'match': 'lookup:*', 'fault': 'http_503', 'times': 3},
]


def build_operator_db(server, tmp_path):
    base = [
        '--endpoint', server.base_url,
        '--state-file', str(tmp_path / 'state.db'),
        '--output', 'json',
        '--timeout', '300ms',
        '--backoff-base', '5ms',
    ]
    run_cli(['submit', '--input', str(INSTANCES / 'instances.jsonl'), *base])
    run_cli(['submit', '--input', str(INSTANCES / 'mixed.jsonl'), *base])
    run_cli([
        'submit',
        '--name', 'web-09',
        '--type', 'c5.large',
        '--region', 'eu-west-1',
        '--image', 'ubuntu-24.04',
        *base,
    ])
    run_cli(['submit', '--input', str(INSTANCES / 'fleet-b.jsonl'), *base])
    return base


def attention(tmp_path, server, extra=()):
    return run_cli([
        'status', '--attention',
        '--endpoint', server.base_url,
        '--state-file', str(tmp_path / 'state.db'),
        *extra,
    ])


def test_attention_surfaces_exactly_what_needs_a_human(
    fakecloud,
    tmp_path,
):
    server = fakecloud(seed=SEED, script=OPERATOR_SCRIPT)
    build_operator_db(server, tmp_path)

    outcome = attention(tmp_path, server, ['--output', 'json'])

    assert outcome.exit_code == 0
    rows = json.loads(outcome.stdout)
    by_name = {row['job']: row for row in rows}
    assert set(by_name) == {'gpu-01', 'web-09', 'node-11'}
    assert by_name['gpu-01']['status'] == 'failed'
    assert 'z9.mega' in by_name['gpu-01']['reason']
    assert by_name['web-09']['reason'] == 'retry_budget_exhausted'
    assert by_name['node-11']['status'] == 'ambiguous'


def test_superseded_failures_stop_alarming(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=OPERATOR_SCRIPT)
    base = build_operator_db(server, tmp_path)
    fixed = tmp_path / 'fixed.jsonl'
    fixed.write_text(
        (INSTANCES / 'mixed.jsonl')
        .read_text()
        .replace('z9.mega', 'p4.xlarge'),
    )
    run_cli(['submit', '--input', str(fixed), *base])

    outcome = attention(tmp_path, server, ['--output', 'json'])

    names = {row['job'] for row in json.loads(outcome.stdout)}
    assert 'gpu-01' not in names


def test_listing_is_exit_zero_but_fail_if_any_alarms(fakecloud, tmp_path):
    server = fakecloud(seed=SEED, script=OPERATOR_SCRIPT)
    build_operator_db(server, tmp_path)

    plain = attention(tmp_path, server)
    wired = attention(tmp_path, server, ['--fail-if-any'])

    assert plain.exit_code == 0
    assert wired.exit_code == 1


def test_healthy_db_alarms_on_nothing(fakecloud, tmp_path):
    server = fakecloud(seed=SEED)
    run_cli([
        'submit',
        '--input', str(INSTANCES / 'instances.jsonl'),
        '--endpoint', server.base_url,
        '--state-file', str(tmp_path / 'state.db'),
        '--output', 'json',
    ])

    outcome = attention(
        tmp_path,
        server,
        ['--output', 'json', '--fail-if-any'],
    )

    assert outcome.exit_code == 0
    assert json.loads(outcome.stdout) == []
