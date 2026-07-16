import os
import random
from collections.abc import AsyncIterable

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
from automation_cli.core.clock import Clock, SystemClock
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


def build_container(opts: GlobalOpts) -> AsyncContainer:
    return make_async_container(
        RuntimeProvider(),
        StateProvider(),
        context={GlobalOpts: opts},
    )
