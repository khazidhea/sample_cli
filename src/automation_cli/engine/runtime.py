import os
import random
from collections.abc import AsyncIterable
from dataclasses import dataclass

import niquests
from dishka import (
    AsyncContainer,
    Provider,
    Scope,
    from_context,
    make_async_container,
    provide,
)
from sqlalchemy.ext.asyncio import AsyncEngine

from automation_cli.cli.options import GlobalOpts
from automation_cli.core import ulid
from automation_cli.core.aimd import AimdLimiter
from automation_cli.core.clock import Clock, SystemClock, rfc3339
from automation_cli.obs.stream import EventStream
from automation_cli.state.engine import Sessions, open_rw, sessions_for

_JITTER_SEED_ENV = 'AUTOMATION_JITTER_SEED'


class RuntimeProvider(Provider):
    """Clock, RNG and narration stream — the determinism seam."""

    scope = Scope.APP

    opts = from_context(provides=GlobalOpts)

    @provide
    def clock(self) -> Clock:
        return SystemClock()

    @provide
    def rng(self) -> random.Random:
        seed = os.environ.get(_JITTER_SEED_ENV)
        return random.Random(seed) if seed else random.Random()

    @provide
    def stream(self, clock: Clock) -> EventStream:
        return EventStream(clock=clock)


class NetProvider(Provider):
    scope = Scope.APP

    @provide
    async def http(self) -> AsyncIterable[niquests.AsyncSession]:
        async with niquests.AsyncSession() as session:
            yield session


class StateProvider(Provider):
    scope = Scope.APP

    @provide
    async def engine(self, opts: GlobalOpts) -> AsyncIterable[AsyncEngine]:
        engine = open_rw(opts.state_file)
        yield engine
        await engine.dispose()

    @provide
    def sessions(self, engine: AsyncEngine) -> Sessions:
        return sessions_for(engine)


@dataclass(frozen=True)
class Wiring:
    """Everything a run resolves from the container, in one bundle."""

    engine: AsyncEngine
    sessions: Sessions
    clock: Clock
    rng: random.Random
    stream: EventStream
    http: niquests.AsyncSession


class WiringProvider(Provider):
    scope = Scope.APP

    wiring = provide(Wiring)


def build_container(opts: GlobalOpts) -> AsyncContainer:
    return make_async_container(
        RuntimeProvider(),
        NetProvider(),
        StateProvider(),
        WiringProvider(),
        context={GlobalOpts: opts},
    )


@dataclass
class RunContext:
    """Wiring one write-run needs everywhere: db, ids, clock, voice."""

    engine: AsyncEngine
    sessions: Sessions
    clock: Clock
    rng: random.Random
    stream: EventStream
    http: niquests.AsyncSession
    endpoint: str
    run_id: str = ''
    limiter: AimdLimiter | None = None

    def now(self) -> str:
        return rfc3339(self.clock.now())

    def mint(self) -> str:
        return ulid.mint(self.rng)

    def mint_id(self, prefix: str) -> str:
        tail = self.mint().lower()
        return f'{prefix}_{tail}'


class ContainerLease:
    """Async context manager owning the DI container's lifecycle."""

    def __init__(self, opts: GlobalOpts) -> None:
        self.container = build_container(opts)

    async def __aenter__(self) -> AsyncContainer:
        return self.container

    async def __aexit__(self, *exc_info) -> None:
        await self.container.close()


async def make_context(
    container: AsyncContainer,
    endpoint: str,
) -> RunContext:
    wiring = await container.get(Wiring)
    return RunContext(
        engine=wiring.engine,
        sessions=wiring.sessions,
        clock=wiring.clock,
        rng=wiring.rng,
        stream=wiring.stream,
        http=wiring.http,
        endpoint=endpoint,
    )
