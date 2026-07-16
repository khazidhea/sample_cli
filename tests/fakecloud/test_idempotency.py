from fastapi.testclient import TestClient

from fakecloud.app import create_app
from tests.helpers import SEED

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
    client = TestClient(create_app(seed=SEED))

    first = post_instance(client)
    replay = post_instance(client)

    assert first.status_code == 201
    assert replay.status_code == 200
    assert replay.json()['replayed'] is True
    assert replay.json()['instance_id'] == first.json()['instance_id']


def test_lookup_by_key_finds_created_instance():
    client = TestClient(create_app(seed=SEED))

    created = post_instance(client)
    found = client.get('/v1/instances', params={'key': KEY})

    assert found.status_code == 200
    assert found.json()['instance_id'] == created.json()['instance_id']
    assert found.json()['state'] == 'running'


def test_lookup_of_unknown_key_is_404():
    client = TestClient(create_app(seed=SEED))

    missing = client.get('/v1/instances', params={'key': 'never-used'})

    assert missing.status_code == 404


def test_same_key_with_different_payload_is_terminal_conflict():
    client = TestClient(create_app(seed=SEED))

    post_instance(client)
    conflict = post_instance(client, type='t3.small')

    assert conflict.status_code == 409


def test_replay_does_not_consume_the_names_next_ordinal():
    client = TestClient(create_app(seed=SEED))

    post_instance(client)
    post_instance(client)
    fresh = post_instance(client, key='another-key')

    reference = TestClient(create_app(seed=SEED))
    post_instance(reference, key='first')
    expected = post_instance(reference, key='second')

    assert fresh.json()['instance_id'] == expected.json()['instance_id']
