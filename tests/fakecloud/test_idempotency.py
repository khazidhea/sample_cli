from fastapi.testclient import TestClient

from fakecloud.app import create_app

PAYLOAD = {
    'name': 'vault-01',
    'type': 'c5.xlarge',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}
KEY = '01J2QV02'


def post_instance(client: TestClient, key: str = KEY, **overrides):
    return client.post(
        '/v1/instances',
        json={**PAYLOAD, **overrides},
        headers={'Idempotency-Key': key},
    )


def test_replay_returns_stored_instance_not_a_new_one():
    client = TestClient(create_app(seed=42))

    first = post_instance(client)
    replay = post_instance(client)

    assert first.status_code == 201
    assert replay.status_code == 200
    assert replay.json()['replayed'] is True
    assert replay.json()['instance_id'] == first.json()['instance_id']


def test_replay_does_not_consume_the_names_next_ordinal():
    client = TestClient(create_app(seed=42))

    post_instance(client)
    post_instance(client)
    fresh = post_instance(client, key='another-key')

    reference = TestClient(create_app(seed=42))
    post_instance(reference, key='first')
    expected = post_instance(reference, key='second')

    assert fresh.json()['instance_id'] == expected.json()['instance_id']
