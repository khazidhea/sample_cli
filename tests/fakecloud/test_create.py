import re

from fastapi.testclient import TestClient

from fakecloud.app import create_app

WEB_PAYLOAD = {
    'name': 'web-01',
    'type': 'c5.large',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}
ID_SHAPE = re.compile('^i-0[0-9a-f]{5}$')


def create_instance(client: TestClient, key: str = '01J2QK7M') -> dict:
    response = client.post(
        '/v1/instances',
        json=WEB_PAYLOAD,
        headers={'Idempotency-Key': key},
    )
    assert response.status_code == 201
    return response.json()


def test_create_returns_shaped_instance_id():
    client = TestClient(create_app(seed=42))

    created = create_instance(client)

    assert ID_SHAPE.match(created['instance_id'])


def test_same_seed_yields_same_id_across_restarts():
    first = create_instance(TestClient(create_app(seed=42)))
    second = create_instance(TestClient(create_app(seed=42)))

    assert first['instance_id'] == second['instance_id']


def test_different_seed_yields_different_id():
    first = create_instance(TestClient(create_app(seed=42)))
    other = create_instance(TestClient(create_app(seed=7)))

    assert first['instance_id'] != other['instance_id']
