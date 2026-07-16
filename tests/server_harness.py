import threading
import time
from dataclasses import dataclass

import uvicorn
from fastapi import FastAPI

_STARTUP_TIMEOUT = 5.0
_POLL_INTERVAL = 0.005


@dataclass
class ServerHandle:
    """A fakecloud instance serving real HTTP from a pytest thread."""

    app: FastAPI
    base_url: str
    server: uvicorn.Server
    thread: threading.Thread

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=_STARTUP_TIMEOUT)
        if self.thread.is_alive():
            raise RuntimeError('fakecloud server thread refused to stop')


def start_server(app: FastAPI, port: int = 0) -> ServerHandle:
    config = uvicorn.Config(
        app,
        host='127.0.0.1',
        port=port,
        log_level='warning',
        timeout_graceful_shutdown=0,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_until_started(server)
    bound_socket = server.servers[0].sockets[0]
    port = bound_socket.getsockname()[1]
    return ServerHandle(
        app=app,
        base_url=f'http://127.0.0.1:{port}',
        server=server,
        thread=thread,
    )


def _wait_until_started(server: uvicorn.Server) -> None:
    deadline = time.monotonic() + _STARTUP_TIMEOUT
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError('fakecloud server did not start in time')
        time.sleep(_POLL_INTERVAL)
