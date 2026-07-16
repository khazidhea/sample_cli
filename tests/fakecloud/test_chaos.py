from fastapi.testclient import TestClient

from fakecloud.app import create_app
from fakecloud.chaos import Dials
from tests.helpers import SEED

PAYLOAD = {
    'name': 'soak-01',
    'type': 'c5.large',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}


def post(client, index):
    return client.post(
        '/v1/instances',
        json={**PAYLOAD, 'name': f'soak-{index}'},
        headers={'Idempotency-Key': f'key-{index}'},
    )


def test_full_fail_rate_turns_every_create_into_a_500():
    client = TestClient(create_app(seed=SEED, dials=Dials(fail_rate=1.0)))

    codes = {post(client, index).status_code for index in range(5)}

    assert codes == {500}


def test_zero_dials_leave_the_service_healthy():
    client = TestClient(create_app(seed=SEED))

    codes = {post(client, index).status_code for index in range(5)}

    assert codes == {201}


def test_same_seed_same_failure_sequence():
    def sequence():
        client = TestClient(create_app(
            seed=7,
            dials=Dials(fail_rate=0.5),
        ))
        return [post(client, index).status_code for index in range(10)]

    assert sequence() == sequence()
