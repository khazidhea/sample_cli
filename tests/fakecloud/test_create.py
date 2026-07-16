import re

from fastapi.testclient import TestClient

from fakecloud.app import create_app
from tests.helpers import SEED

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
    client = TestClient(create_app(seed=SEED))

    created = create_instance(client)

    assert ID_SHAPE.match(created['instance_id'])


def test_same_seed_yields_same_id_across_restarts():
    first = create_instance(TestClient(create_app(seed=SEED)))
    second = create_instance(TestClient(create_app(seed=SEED)))

    assert first['instance_id'] == second['instance_id']


def test_different_seed_yields_different_id():
    first = create_instance(TestClient(create_app(seed=SEED)))
    other = create_instance(TestClient(create_app(seed=7)))

    assert first['instance_id'] != other['instance_id']


def test_id_does_not_depend_on_request_order():
    lone = create_instance(TestClient(create_app(seed=SEED)))

    crowded_client = TestClient(create_app(seed=SEED))
    for unrelated in range(3):
        crowded_client.post(
            '/v1/instances',
            json={**WEB_PAYLOAD, 'name': f'db-{unrelated}'},
            headers={'Idempotency-Key': f'key-{unrelated}'},
        )
    late = create_instance(crowded_client)

    assert late['instance_id'] == lone['instance_id']


def test_unknown_instance_type_is_a_400_with_the_reason():
    client = TestClient(create_app(seed=SEED))

    response = client.post(
        '/v1/instances',
        json={**WEB_PAYLOAD, 'type': 'z9.mega'},
        headers={'Idempotency-Key': 'bad-type-key'},
    )

    assert response.status_code == 400
    assert 'z9.mega' in response.json()['detail']


def test_second_create_of_same_name_draws_next_id():
    client = TestClient(create_app(seed=SEED))

    first = create_instance(client, key='key-one')
    second = create_instance(client, key='key-two')

    assert first['instance_id'] != second['instance_id']
