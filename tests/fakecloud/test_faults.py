import httpx
import niquests
import pytest
from fastapi.testclient import TestClient

from fakecloud.app import create_app
from tests.helpers import SEED

PAYLOAD = {
    'name': 'db-01',
    'type': 'r6.xlarge',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}


def post(client, name: str = 'db-01', key: str = 'key-db'):
    return client.post(
        '/v1/instances',
        json={**PAYLOAD, 'name': name},
        headers={'Idempotency-Key': key},
    )


def test_scripted_500_fires_exactly_times_then_clears():
    client = TestClient(create_app(
        seed=SEED,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 2}],
    ))

    codes = [post(client).status_code for _ in range(3)]

    assert codes == [500, 500, 201]


def test_scripted_fault_never_creates_anything():
    app = create_app(
        seed=SEED,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 1}],
    )
    client = TestClient(app)

    post(client)

    assert app.state.store.instances == {}


def test_rate_limit_answers_429_with_retry_after():
    client = TestClient(create_app(seed=SEED, rate_limit=3.0))

    codes = [
        post(client, name=f'node-{index}', key=f'key-{index}').status_code
        for index in range(5)
    ]

    assert codes.count(201) == 3
    assert codes.count(429) == 2
    limited = post(client, name='node-9', key='key-9')
    assert limited.status_code == 429
    assert int(limited.headers['Retry-After']) >= 1


def test_stall_before_create_times_out_and_creates_nothing(fakecloud):
    server = fakecloud(
        seed=SEED,
        script=[{'match': 'kafka-01', 'fault': 'stall_before_create'}],
    )

    with pytest.raises(httpx.ReadTimeout):
        httpx.post(
            f'{server.base_url}/v1/instances',
            json={**PAYLOAD, 'name': 'kafka-01'},
            headers={'Idempotency-Key': 'key-kafka'},
            timeout=0.3,
        )

    assert server.app.state.store.instances == {}
    lookup = httpx.get(
        f'{server.base_url}/v1/instances',
        params={'key': 'key-kafka'},
    )
    assert lookup.status_code == 404


def test_drop_response_after_create_is_a_transport_error(fakecloud):
    server = fakecloud(
        seed=SEED,
        script=[{
            'match': 'cache-02',
            'fault': 'drop_response_after_create',
            'times': 1,
        }],
    )

    torn_connection = (
        niquests.exceptions.ConnectionError,
        niquests.exceptions.ChunkedEncodingError,
    )
    with pytest.raises(torn_connection):
        niquests.post(
            f'{server.base_url}/v1/instances',
            json={**PAYLOAD, 'name': 'cache-02'},
            headers={'Idempotency-Key': 'key-cache'},
            timeout=2,
        )

    lookup = httpx.get(
        f'{server.base_url}/v1/instances',
        params={'key': 'key-cache'},
    )
    assert lookup.status_code == 200
    assert lookup.json()['state'] == 'running'


def test_fail_after_create_returns_500_but_creates(fakecloud):
    server = fakecloud(
        seed=SEED,
        script=[{
            'match': 'vault-01',
            'fault': 'fail_after_create',
            'times': 1,
        }],
    )

    first = httpx.post(
        f'{server.base_url}/v1/instances',
        json={**PAYLOAD, 'name': 'vault-01'},
        headers={'Idempotency-Key': 'key-vault'},
    )
    replay = httpx.post(
        f'{server.base_url}/v1/instances',
        json={**PAYLOAD, 'name': 'vault-01'},
        headers={'Idempotency-Key': 'key-vault'},
    )

    assert first.status_code == 500
    assert replay.status_code == 200
    assert replay.json()['replayed'] is True
    assert len(server.app.state.store.instances) == 1


def test_lookup_faults_degrade_the_answer_channel():
    client = TestClient(create_app(
        seed=SEED,
        script=[{'match': 'lookup:*', 'fault': 'http_503', 'times': 2}],
    ))
    post(client, name='node-11', key='key-11')

    codes = [
        client.get('/v1/instances', params={'key': 'key-11'}).status_code
        for _ in range(3)
    ]

    assert codes == [503, 503, 200]


def test_unmatched_names_are_untouched():
    client = TestClient(create_app(
        seed=SEED,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 2}],
    ))

    response = post(client, name='web-01', key='key-web')

    assert response.status_code == 201
