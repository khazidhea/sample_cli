import os
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import niquests
from sqlalchemy.ext.asyncio import AsyncEngine

from automation_cli.cli.options import GlobalOpts
from automation_cli.core import ulid
from automation_cli.core.aimd import AimdLimiter
from automation_cli.core.clock import Clock, SystemClock, rfc3339
from automation_cli.obs.stream import EventStream
from automation_cli.state.engine import Sessions, open_rw, sessions_for

_JITTER_SEED_ENV = 'AUTOMATION_JITTER_SEED'


def _seeded_rng() -> random.Random:
    """The determinism seam: a fixed seed makes jitter replayable."""
    seed = os.environ.get(_JITTER_SEED_ENV)
    return random.Random(seed) if seed else random.Random()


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


@asynccontextmanager
async def open_context(opts: GlobalOpts) -> AsyncIterator[RunContext]:
    """Own the run's resources: the state engine and the HTTP session."""
    clock = SystemClock()
    engine = open_rw(opts.state_file)
    try:
        async with niquests.AsyncSession() as http:
            yield RunContext(
                engine=engine,
                sessions=sessions_for(engine),
                clock=clock,
                rng=_seeded_rng(),
                stream=EventStream(clock=clock),
                http=http,
                endpoint=opts.endpoint,
            )
    finally:
        await engine.dispose()
