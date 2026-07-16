import contextlib
import socket
import subprocess
import sys
import time

import httpx
import pytest

pytestmark = pytest.mark.subprocess

_STARTUP_DEADLINE = 10.0

PAYLOAD = {
    'name': 'web-01',
    'type': 'c5.large',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}


def free_port() -> int:
    probe = socket.socket()
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def _stop(server: subprocess.Popen) -> None:
    server.terminate()
    server.wait(timeout=10)


def test_fakecloud_binary_serves_the_api():
    port = free_port()
    with contextlib.ExitStack() as stack:
        server = subprocess.Popen(
            [sys.executable, '-m', 'fakecloud', '--port', str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stack.callback(_stop, server)
        created = _post_until_up(port)
        assert created.status_code == 201
        assert created.json()['instance_id'].startswith('i-0')


def _post_until_up(port: int) -> httpx.Response:
    deadline = time.monotonic() + _STARTUP_DEADLINE
    while time.monotonic() < deadline:
        try:
            return httpx.post(
                f'http://127.0.0.1:{port}/v1/instances',
                json=PAYLOAD,
                headers={'Idempotency-Key': 'smoke'},
            )
        except httpx.ConnectError:
            time.sleep(0.05)
    raise TimeoutError('fakecloud binary never came up')
