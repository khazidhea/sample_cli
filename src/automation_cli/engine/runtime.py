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
from automation_cli.state import tx
from automation_cli.state.engine import Sessions, open_rw, sessions_for

_JITTER_SEED_ENV = 'AUTOMATION_JITTER_SEED'
_MS_PER_SECOND = 1000


def _seeded_rng() -> random.Random:
    """The determinism seam: a fixed seed makes jitter replayable."""
    seed = os.environ.get(_JITTER_SEED_ENV)
    return random.Random(seed) if seed else random.Random()


@dataclass
class RunContext:
    """Wiring one write-run needs everywhere: db, ids, clock, voice.

    Complete from birth — open_context yields it with the run id
    minted and the limiter installed, so no caller ever sees a
    half-assembled context.
    """

    engine: AsyncEngine
    sessions: Sessions
    clock: Clock
    rng: random.Random
    stream: EventStream
    http: niquests.AsyncSession
    endpoint: str
    run_id: str
    limiter: AimdLimiter

    def now(self) -> str:
        return rfc3339(self.clock.now())

    @property
    def writer(self) -> tx.Writer:
        """The run's pen for journal+snapshot transitions."""
        return tx.Writer(
            sessions=self.sessions,
            run_id=self.run_id,
            now=self.now,
        )

    def mint(self) -> str:
        return ulid.mint(self.rng, _epoch_ms(self.clock))

    def mint_id(self, prefix: str) -> str:
        tail = self.mint().lower()
        return f'{prefix}_{tail}'


@asynccontextmanager
async def open_context(
    opts: GlobalOpts,
    rate: float,
) -> AsyncIterator[RunContext]:
    """Own the run's resources: the state engine and the HTTP session."""
    clock = SystemClock()
    rng = _seeded_rng()
    run_id = _mint_run_id(rng, clock)
    engine = open_rw(opts.state_file)
    try:
        async with niquests.AsyncSession() as http:
            yield RunContext(
                engine=engine,
                sessions=sessions_for(engine),
                clock=clock,
                rng=rng,
                stream=EventStream(clock=clock, run_id=run_id),
                http=http,
                endpoint=opts.endpoint,
                run_id=run_id,
                limiter=AimdLimiter(clock=clock, rate=rate),
            )
    finally:
        await engine.dispose()


def _mint_run_id(rng: random.Random, clock: Clock) -> str:
    tail = ulid.mint(rng, _epoch_ms(clock)).lower()
    return f'r_{tail}'


def _epoch_ms(clock: Clock) -> int:
    return int(clock.now().timestamp() * _MS_PER_SECOND)
