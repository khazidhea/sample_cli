from fastapi import FastAPI

from fakecloud.faults.script import FaultScript
from fakecloud.routes.instances import register_routes
from fakecloud.store import Store


def create_app(seed: int, script: list[dict] | None = None) -> FastAPI:
    app = FastAPI(title='fakecloud')
    store = Store(seed=seed)
    app.state.store = store
    app.state.requests_seen = 0
    _install_request_counter(app)
    register_routes(app, store, FaultScript(script))
    return app


def _install_request_counter(app: FastAPI) -> None:
    @app.middleware('http')
    async def count_requests(request, call_next):
        app.state.requests_seen += 1
        return await call_next(request)
