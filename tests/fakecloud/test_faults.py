from fastapi.testclient import TestClient

from fakecloud.app import create_app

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
        seed=42,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 2}],
    ))

    codes = [post(client).status_code for _ in range(3)]

    assert codes == [500, 500, 201]


def test_scripted_fault_never_creates_anything():
    app = create_app(
        seed=42,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 1}],
    )
    client = TestClient(app)

    post(client)

    assert app.state.store.instances == {}


def test_rate_limit_answers_429_with_retry_after():
    client = TestClient(create_app(seed=42, rate_limit=3.0))

    codes = [
        post(client, name=f'node-{index}', key=f'key-{index}').status_code
        for index in range(5)
    ]

    assert codes.count(201) == 3
    assert codes.count(429) == 2
    limited = post(client, name='node-9', key='key-9')
    assert limited.status_code == 429
    assert int(limited.headers['Retry-After']) >= 1


def test_unmatched_names_are_untouched():
    client = TestClient(create_app(
        seed=42,
        script=[{'match': 'db-01', 'fault': 'http_500', 'times': 2}],
    ))

    response = post(client, name='web-01', key='key-web')

    assert response.status_code == 201
