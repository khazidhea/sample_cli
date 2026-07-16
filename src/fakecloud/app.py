from fastapi import FastAPI

from fakecloud.chaos import Chaos, Dials
from fakecloud.dropper import ConnectionDropper
from fakecloud.faults.script import FaultScript
from fakecloud.ratelimit import TokenBucket
from fakecloud.routes.instances import ServiceParts, register_routes
from fakecloud.store import Store


def create_app(
    seed: int,
    script: list[dict] | None = None,
    rate_limit: float | None = None,
    latency: float = 0,
    dials: Dials | None = None,
) -> FastAPI:
    app = FastAPI(title='fakecloud')
    store = Store(seed=seed)
    app.state.store = store
    app.state.requests_seen = 0
    _install_request_counter(app)
    app.add_middleware(ConnectionDropper)
    register_routes(app, ServiceParts(
        store=store,
        script=FaultScript(script),
        bucket=TokenBucket(rate_limit) if rate_limit else None,
        latency=latency,
        chaos=Chaos(dials or Dials(), seed),
    ))
    return app


def _install_request_counter(app: FastAPI) -> None:
    @app.middleware('http')
    async def count_requests(request, call_next):
        app.state.requests_seen += 1
        return await call_next(request)
