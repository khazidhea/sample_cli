import pytest

from fakecloud.app import create_app
from tests.server_harness import ServerHandle, start_server


@pytest.fixture
def fakecloud():
    """Factory for live fakecloud servers on OS-assigned ports."""
    started: list[ServerHandle] = []

    def factory(**app_kwargs) -> ServerHandle:
        handle = start_server(create_app(**app_kwargs))
        started.append(handle)
        return handle

    yield factory

    for handle in started:
        handle.stop()
