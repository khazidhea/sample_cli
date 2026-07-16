from dataclasses import dataclass
from pathlib import Path

DEFAULT_STATE_FILE = Path('./state.db')


@dataclass(frozen=True)
class GlobalOpts:
    endpoint: str
    state_file: Path
    output: str
    log_file: Path | None = None


@dataclass(frozen=True)
class TuningOpts:
    """Every write-run dial: pacing, budgets, patience.

    Parsed once at the flag layer, then carried as one value —
    each dial is read where it matters and forwarded nowhere else.
    """

    concurrency: int
    max_attempts: int
    backoff_base: float
    timeout: float
    rate: float
    reconcile_attempts: int
    drain_grace: float
    stale_after: float


@dataclass(frozen=True)
class StatusOpts:
    common: GlobalOpts
    selector: str | None
    history: bool
    verify: bool
    attention: bool
    fail_if_any: bool
    stale_after: float


@dataclass(frozen=True)
class ResumeOpts:
    common: GlobalOpts
    selector: str | None
    scope_hashes: set[str] | None
    tuning: TuningOpts


@dataclass(frozen=True)
class SubmitOpts:
    common: GlobalOpts
    jobs: tuple[dict, ...]
    force: bool
    tuning: TuningOpts
