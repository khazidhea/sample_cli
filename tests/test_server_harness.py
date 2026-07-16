import httpx

from tests.helpers import SEED


def test_fakecloud_fixture_serves_real_http(fakecloud):
    server = fakecloud(seed=SEED)

    payload = {
        'name': 'web-01',
        'type': 'c5.large',
        'region': 'eu-west-1',
        'image': 'ubuntu-24.04',
    }
    created = httpx.post(
        f'{server.base_url}/v1/instances',
        json=payload,
        headers={'Idempotency-Key': 'smoke-key'},
    )
    missing = httpx.get(
        f'{server.base_url}/v1/instances',
        params={'key': 'never-used'},
    )

    assert created.status_code == 201
    assert missing.status_code == 404


def test_fakecloud_fixture_allocates_distinct_ports(fakecloud):
    first = fakecloud(seed=1)
    second = fakecloud(seed=2)

    assert first.base_url != second.base_url
