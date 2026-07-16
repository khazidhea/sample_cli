from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class GlobalOpts:
    endpoint: str
    state_file: Path
    output: str


@dataclass(frozen=True)
class TuningOpts:
    """Every write-run dial: pacing, budgets, patience.

    Parsed once at the flag layer, then carried as one value —
    each dial is read where it matters and forwarded nowhere else.
    """

    concurrency: int = 4
    max_attempts: int = 5
    backoff_base: float = 0.5
    timeout: float = 10.0
    rate: float = 10.0
    reconcile_attempts: int = 3
    drain_grace: float = 5.0
    stale_after: float = 60.0


@dataclass(frozen=True)
class StatusOpts:
    common: GlobalOpts
    selector: str | None = None
    history: bool = False
    verify: bool = False
    attention: bool = False
    fail_if_any: bool = False
    stale_after: float = 60.0


@dataclass(frozen=True)
class ResumeOpts:
    common: GlobalOpts
    selector: str | None = None
    scope_hashes: set[str] | None = None
    tuning: TuningOpts = field(default_factory=TuningOpts)


@dataclass(frozen=True)
class SubmitOpts:
    common: GlobalOpts
    jobs: tuple[dict, ...]
    force: bool = False
    tuning: TuningOpts = field(default_factory=TuningOpts)
